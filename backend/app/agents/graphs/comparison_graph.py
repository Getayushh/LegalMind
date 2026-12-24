from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select

from app.agents.runtime import get_runtime
from app.agents.states.schemas import ContractComparisonState
from app.agents.tools.registry import tool_registry
from app.models.entities import ClauseRecord, Contract, WorkflowRun
from app.repositories.audit import record_audit_event, record_workflow_event
from app.services.comparison.diff_engine import compare_clause_sets


def _emit(state: ContractComparisonState, node: str, event_type: str = "node_completed", payload: dict | None = None) -> None:
    rt = get_runtime(state["workflow_id"])
    wf = rt.db.get(WorkflowRun, state["workflow_id"])
    if wf:
        wf.current_step = node
    record_workflow_event(
        rt.db,
        organization_id=rt.organization_id,
        workflow_id=rt.workflow_id,
        event_type=event_type,
        node_name=node,
        payload=payload or {},
        commit=True,
    )


def _load_clauses(contract_id: str, doc_id: str | None, workflow_id: str) -> list[dict[str, Any]]:
    rt = get_runtime(workflow_id)
    stmt = select(ClauseRecord).where(
        ClauseRecord.contract_id == contract_id,
        ClauseRecord.organization_id == rt.organization_id,
    )
    if doc_id:
        stmt = stmt.where(ClauseRecord.document_id == doc_id)
    clauses = list(rt.db.scalars(stmt.order_by(ClauseRecord.page_number, ClauseRecord.created_at)))
    return [
        {
            "id": c.id,
            "clause_type": c.clause_type,
            "section_title": c.section_title,
            "clause_text": c.clause_text,
            "page_number": c.page_number,
        }
        for c in clauses
    ]


def _node_validate_documents(state: ContractComparisonState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    orig_c = rt.db.scalar(
        select(Contract).where(
            Contract.id == state["original_contract_id"],
            Contract.organization_id == rt.organization_id,
        )
    )
    rev_c = rt.db.scalar(
        select(Contract).where(
            Contract.id == state["revised_contract_id"],
            Contract.organization_id == rt.organization_id,
        )
    )
    if not orig_c or not rev_c:
        raise ValueError("One or both contracts could not be found in your organization.")
    _emit(state, "validate_documents", payload={"original": orig_c.title, "revised": rev_c.title})
    return {"current_step": "validate_documents"}


def _node_parse_and_extract(state: ContractComparisonState) -> dict[str, Any]:
    orig = _load_clauses(state["original_contract_id"], state.get("original_version_doc_id"), state["workflow_id"])
    rev = _load_clauses(state["revised_contract_id"], state.get("revised_version_doc_id"), state["workflow_id"])
    _emit(state, "extract_clauses", payload={"original_clauses": len(orig), "revised_clauses": len(rev)})
    return {"current_step": "extract_clauses", "original_clauses": orig, "revised_clauses": rev}


def _node_match_and_compare(state: ContractComparisonState) -> dict[str, Any]:
    diffs = compare_clause_sets(state.get("original_clauses", []), state.get("revised_clauses", []))
    diff_dicts = [d.__dict__ for d in diffs]
    summary = {
        "added": sum(1 for d in diff_dicts if d["change_type"] == "added"),
        "removed": sum(1 for d in diff_dicts if d["change_type"] == "removed"),
        "modified": sum(1 for d in diff_dicts if d["change_type"] == "modified"),
        "unchanged": sum(1 for d in diff_dicts if d["change_type"] == "unchanged"),
    }
    _emit(state, "compare_changes", payload=summary)
    return {"current_step": "compare_changes", "clause_diffs": diff_dicts}


def _node_analyse_policy_impact(state: ContractComparisonState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    pb = tool_registry.execute("get_company_playbook", rt.tool_ctx, {"contract_type": None})
    rules = pb["rules"]
    impacts: list[dict[str, Any]] = []
    for d in state.get("clause_diffs", []):
        if d["change_type"] == "unchanged":
            continue
        cats = d.get("change_categories", [])
        severity = "low"
        if any(c in {"liability_or_indemnity", "changed_payment_terms", "changed_amounts"} for c in cats):
            severity = "high"
        elif any(c in {"termination_or_notice", "renewal_terms", "changed_dates"} for c in cats):
            severity = "medium"

        related_rules = [
            r["rule_name"]
            for r in rules
            if any(kw in (r.get("clause_type", "") + " " + r.get("rule_name", "")).lower() for kw in ["liab", "pay", "term", "renew"] if kw in " ".join(cats))
        ]
        impacts.append(
            {
                "clause_title": d["clause_title"],
                "change_type": d["change_type"],
                "impact_severity": severity,
                "categories": cats,
                "related_policies": related_rules,
                "verification_status": "verified",
            }
        )
    _emit(state, "analyse_policy_impact", payload={"impacts": len(impacts)})
    return {"current_step": "analyse_policy_impact", "policy_impacts": impacts, "verified_changes": state.get("clause_diffs", [])}


def _node_generate_and_persist(state: ContractComparisonState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    diffs = state.get("verified_changes", [])
    report = {
        "original_contract_id": state["original_contract_id"],
        "revised_contract_id": state["revised_contract_id"],
        "summary": {
            "added": sum(1 for d in diffs if d["change_type"] == "added"),
            "removed": sum(1 for d in diffs if d["change_type"] == "removed"),
            "modified": sum(1 for d in diffs if d["change_type"] == "modified"),
            "unchanged": sum(1 for d in diffs if d["change_type"] == "unchanged"),
        },
        "diffs": diffs,
        "policy_impacts": state.get("policy_impacts", []),
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    wf = rt.db.get(WorkflowRun, rt.workflow_id)
    if wf:
        wf.status = "completed"
        wf.current_step = "persist_results"
        wf.output_json = report
        wf.completed_at = datetime.now(timezone.utc)
    record_audit_event(
        rt.db,
        organization_id=rt.organization_id,
        user_id=rt.user_id,
        action="workflow.contract_comparison.completed",
        resource_type="workflow",
        resource_id=rt.workflow_id,
    )
    rt.db.commit()
    _emit(state, "persist_results", event_type="workflow_completed", payload=report["summary"])
    return {"current_step": "persist_results", "final_output": report}


def build_contract_comparison_graph(checkpointer):
    graph = StateGraph(ContractComparisonState)
    graph.add_node("validate_documents", _node_validate_documents)
    graph.add_node("extract_clauses", _node_parse_and_extract)
    graph.add_node("compare_changes", _node_match_and_compare)
    graph.add_node("analyse_policy_impact", _node_analyse_policy_impact)
    graph.add_node("persist_results", _node_generate_and_persist)

    graph.add_edge(START, "validate_documents")
    graph.add_edge("validate_documents", "extract_clauses")
    graph.add_edge("extract_clauses", "compare_changes")
    graph.add_edge("compare_changes", "analyse_policy_impact")
    graph.add_edge("analyse_policy_impact", "persist_results")
    graph.add_edge("persist_results", END)
    return graph.compile(checkpointer=checkpointer)
