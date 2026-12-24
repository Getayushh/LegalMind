from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select

from app.agents.prompts.templates import (
    NEGOTIATION_SYSTEM,
    build_negotiation_prompt,
)
from app.agents.runtime import get_runtime, parse_json_safely
from app.agents.states.schemas import NegotiationState
from app.agents.tools.registry import tool_registry
from app.models.entities import ApprovalRequest, EmailDraft, ReviewFinding, WorkflowRun
from app.repositories.audit import record_audit_event, record_workflow_event
from app.services.llm.base import LLMProviderError, LLMRequest

logger = logging.getLogger(__name__)

# Deterministic playbook-grounded draft fallbacks (explicitly marked DRAFT)
DRAFT_REPLACEMENTS: dict[str, tuple[str, str]] = {
    "limitation_of_liability": (
        "Each party's aggregate liability arising out of or related to this Agreement shall not exceed the total fees paid or payable in the twelve (12) months preceding the claim, excluding willful misconduct, fraud, and confidentiality breaches.",
        "Replaces unlimited exposure with a balanced, market-standard 12-month fee cap.",
    ),
    "termination": (
        "Either party may terminate this Agreement for convenience upon thirty (30) days' prior written notice, or for material breach if uncured within fifteen (15) days after written notice.",
        "Eliminates unilateral termination without notice and adds a mutual cure window.",
    ),
    "indemnification": (
        "Each party shall indemnify the other solely against third-party claims directly caused by gross negligence, willful misconduct, or infringement of third-party intellectual property rights, subject to the liability cap.",
        "Narrows broad one-sided indemnification to mutual, controllable risks.",
    ),
    "payment_terms": (
        "All undisputed invoices shall be payable within thirty (30) days of receipt (Net 30). Late fees apply only after ten (10) business days' written notice of delinquency.",
        "Aligns payment timeline with standard Net 30 treasury policy.",
    ),
    "renewal": (
        "This Agreement shall not automatically renew. Any renewal requires mutual written agreement at least thirty (30) days prior to the expiration date, or if auto-renewal applies, either party may opt out with thirty (30) days' prior written notice.",
        "Prevents unintended lock-in from silent automatic renewal.",
    ),
}


def _emit(state: NegotiationState, node: str, event_type: str = "node_completed", payload: dict | None = None) -> None:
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


def _node_load_findings(state: NegotiationState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    findings = list(
        rt.db.scalars(
            select(ReviewFinding).where(
                ReviewFinding.contract_id == state["contract_id"],
                ReviewFinding.organization_id == rt.organization_id,
                ReviewFinding.verification_status != "rejected",
                ReviewFinding.severity.in_(["critical", "high", "medium"]),
            )
        )
    )
    items = [
        {
            "id": f.id,
            "category": f.category,
            "severity": f.severity,
            "description": f.description,
            "evidence_text": f.evidence_text,
            "page_number": f.page_number,
            "related_policy_id": f.related_policy_id,
            "suggested_action": f.suggested_action,
        }
        for f in findings
    ]
    _emit(state, "load_review_findings", payload={"findings": len(items)})
    return {"current_step": "load_review_findings", "risk_findings": items}


def _node_retrieve_positions(state: NegotiationState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    pb = tool_registry.execute("get_company_playbook", rt.tool_ctx, {"contract_type": None})
    _emit(state, "retrieve_company_positions", payload={"rules": len(pb["rules"])})
    return {"current_step": "retrieve_company_positions", "approved_positions": pb["rules"]}


def _node_select_targets(state: NegotiationState) -> dict[str, Any]:
    findings = state.get("risk_findings", [])
    order = {"critical": 0, "high": 1, "medium": 2}
    targets = sorted(findings, key=lambda x: order.get(x["severity"], 3))[:10]
    _emit(state, "select_negotiation_targets", payload={"targets": len(targets)})
    return {"current_step": "select_negotiation_targets", "negotiation_targets": targets}


def _node_draft_alternatives(state: NegotiationState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    positions = state.get("approved_positions", [])
    targets = state.get("negotiation_targets", [])
    proposals: list[dict[str, Any]] = []

    # Single batched LLM call for ALL negotiation targets (free-tier quota friendly:
    # cuts up to 10 sequential calls down to 1!)
    llm_drafts_by_id: dict[str, dict[str, str]] = {}
    if targets and rt.llm_router.primary.is_configured():
        try:
            batch_blocks = []
            for idx, tgt in enumerate(targets):
                cat = tgt.get("category", "general")
                matched_pol = next(
                    (p for p in positions if p.get("id") == tgt.get("related_policy_id") or p.get("clause_type") == cat),
                    None,
                )
                key = str(tgt.get("id") or idx)
                batch_blocks.append(f"TARGET_KEY: {key}\n{build_negotiation_prompt(tgt, matched_pol)}")
            batch_prompt = (
                "Draft alternative replacement clauses for ALL targets below. "
                "Return ONLY a JSON array where each object has keys: "
                "target_key, suggested_clause, rationale.\n\n"
                + "\n\n---\n\n".join(batch_blocks)
            )
            resp = rt.llm_router.generate(
                LLMRequest(
                    system_prompt=NEGOTIATION_SYSTEM,
                    user_prompt=batch_prompt,
                    temperature=0.1,
                    json_mode=True,
                ),
                db=rt.db,
                organization_id=rt.organization_id,
                workflow_id=rt.workflow_id,
            )
            if not resp.is_mock:
                parsed = parse_json_safely(resp.content)
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, dict) and item.get("target_key") and item.get("suggested_clause"):
                            llm_drafts_by_id[str(item["target_key"])] = {
                                "suggested_clause": str(item["suggested_clause"]),
                                "rationale": str(item.get("rationale", "")),
                            }
        except (LLMProviderError, ValueError, TypeError) as exc:
            logger.warning("Negotiation batched LLM draft skipped: %s", type(exc).__name__)

    for idx, tgt in enumerate(targets):
        cat = tgt.get("category", "general")
        matched_pol = next(
            (p for p in positions if p.get("id") == tgt.get("related_policy_id") or p.get("clause_type") == cat),
            None,
        )
        key = str(tgt.get("id") or idx)
        llm_item = llm_drafts_by_id.get(key)
        if llm_item:
            suggested_clause = llm_item["suggested_clause"]
            rationale = llm_item["rationale"]
            source = "llm_draft"
        elif matched_pol and matched_pol.get("preferred_wording"):
            suggested_clause = matched_pol["preferred_wording"]
            rationale = f"Aligned with approved company policy '{matched_pol['rule_name']}'."
            source = "playbook_template"
        else:
            base_key = next((k for k in DRAFT_REPLACEMENTS if k in cat), None)
            if base_key:
                suggested_clause, rationale = DRAFT_REPLACEMENTS[base_key]
            else:
                suggested_clause = f"[DRAFT — LEGAL REVIEW REQUIRED] {tgt.get('suggested_action') or 'Revise clause to establish balanced mutual obligations.'}"
                rationale = "Based on identified risk mitigation recommendation; requires counsel tailoring."
            source = "playbook_template"

        proposals.append(
            {
                "finding_id": tgt.get("id"),
                "clause_title": cat.replace("_", " ").title(),
                "category": cat,
                "priority": tgt.get("severity", "medium"),
                "page_number": tgt.get("page_number"),
                "original_clause": tgt.get("evidence_text", ""),
                "suggested_clause": suggested_clause,
                "rationale": rationale,
                "policy_reference": matched_pol.get("rule_name") if matched_pol else None,
                "draft_source": source,
                "approval_status": "draft",
            }
        )

    _emit(state, "draft_alternative_clauses", payload={"proposals": len(proposals), "llm_drafted": len(llm_drafts_by_id)})
    return {"current_step": "draft_alternative_clauses", "alternative_proposals": proposals}


def _node_verify_proposals(state: NegotiationState) -> dict[str, Any]:
    proposals = state.get("alternative_proposals", [])
    verified = [
        {**p, "verified": bool(p.get("suggested_clause", "").strip())}
        for p in proposals
    ]
    summary = (
        f"Prepared {len(verified)} draft negotiation proposal(s). "
        "All replacement wording is a DRAFT and requires review by qualified legal counsel before sending."
    )
    _emit(state, "verify_proposals", payload={"verified_proposals": len(verified)})
    return {"current_step": "verify_proposals", "verified_proposals": verified, "negotiation_summary": summary}


def _node_human_approval(state: NegotiationState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    proposals = state.get("verified_proposals", [])
    approval_id = state.get("approval_request_id")
    if not approval_id:
        req = ApprovalRequest(
            organization_id=rt.organization_id,
            workflow_id=rt.workflow_id,
            action_type="negotiation_position_approval",
            requested_by=rt.user_id,
            payload_json={
                "contract_id": state["contract_id"],
                "proposals_count": len(proposals),
                "summary": state.get("negotiation_summary"),
            },
            approval_status="pending",
        )
        rt.db.add(req)
        wf = rt.db.get(WorkflowRun, rt.workflow_id)
        if wf:
            wf.status = "waiting_for_approval"
            wf.current_step = "human_approval"
            wf.output_json = {
                "proposals": proposals,
                "summary": state.get("negotiation_summary"),
                "approval_status": "pending",
            }
        rt.db.commit()
        rt.db.refresh(req)
        approval_id = req.id
        _emit(state, "human_approval", event_type="approval_requested", payload={"approval_id": approval_id})

    decision_payload = interrupt(
        {
            "approval_id": approval_id,
            "workflow_id": rt.workflow_id,
            "message": "Approve proposed negotiation positions before finalizing the redline draft.",
        }
    )
    decision = "approved"
    if isinstance(decision_payload, dict):
        decision = str(decision_payload.get("decision", "approved")).lower()

    updated_proposals = [{**p, "approval_status": decision} for p in proposals]
    out = {
        "contract_id": state["contract_id"],
        "summary": state.get("negotiation_summary"),
        "proposals": updated_proposals,
        "approval_status": decision,
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }

    wf = rt.db.get(WorkflowRun, rt.workflow_id)
    if wf:
        wf.status = "completed" if decision == "approved" else "cancelled"
        wf.current_step = "human_approval"
        wf.output_json = out
        wf.completed_at = datetime.now(timezone.utc)

    # Also prepare a draft vendor email (never auto-sent!)
    if decision == "approved" and updated_proposals:
        bullet_lines = "\n".join(
            f"- {p['clause_title']} (Page {p.get('page_number') or 'N/A'}): {p['rationale']}"
            for p in updated_proposals[:8]
        )
        rt.db.add(
            EmailDraft(
                organization_id=rt.organization_id,
                contract_id=state["contract_id"],
                workflow_id=rt.workflow_id,
                subject="Proposed Revisions & Review Comments — Contract Draft",
                body=(
                    "Hello Team,\n\n"
                    "Thank you for sharing the draft agreement. Following our internal review, "
                    "we would appreciate discussing the following proposed revisions:\n\n"
                    f"{bullet_lines}\n\n"
                    "We have prepared a draft redline with suggested wording for your consideration. "
                    "Please let us know a convenient time to review these points.\n\n"
                    "Best regards,\n[Your Name / Legal Operations]"
                ),
                recipients_json=["[vendor-contact@example.com]"],
                supporting_findings_json=[{"title": p["clause_title"], "page": p.get("page_number")} for p in updated_proposals],
                status="draft",
                created_by=rt.user_id,
            )
        )

    record_audit_event(
        rt.db,
        organization_id=rt.organization_id,
        user_id=rt.user_id,
        action=f"workflow.negotiation.{decision}",
        resource_type="contract",
        resource_id=state["contract_id"],
        metadata={"workflow_id": rt.workflow_id, "proposals": len(updated_proposals)},
    )
    rt.db.commit()
    _emit(state, "human_approval", event_type="workflow_completed", payload={"approval_status": decision})
    return {"current_step": "human_approval", "approval_status": decision, "final_output": out}


def build_negotiation_graph(checkpointer):
    graph = StateGraph(NegotiationState)
    graph.add_node("load_review_findings", _node_load_findings)
    graph.add_node("retrieve_company_positions", _node_retrieve_positions)
    graph.add_node("select_negotiation_targets", _node_select_targets)
    graph.add_node("draft_alternative_clauses", _node_draft_alternatives)
    graph.add_node("verify_proposals", _node_verify_proposals)
    graph.add_node("human_approval", _node_human_approval)

    graph.add_edge(START, "load_review_findings")
    graph.add_edge("load_review_findings", "retrieve_company_positions")
    graph.add_edge("retrieve_company_positions", "select_negotiation_targets")
    graph.add_edge("select_negotiation_targets", "draft_alternative_clauses")
    graph.add_edge("draft_alternative_clauses", "verify_proposals")
    graph.add_edge("verify_proposals", "human_approval")
    graph.add_edge("human_approval", END)
    return graph.compile(checkpointer=checkpointer)
