from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.agents.runtime import get_runtime
from app.agents.states.schemas import ObligationMonitoringState
from app.agents.tools.registry import tool_registry
from app.models.entities import ApprovalRequest, Contract, Obligation, WorkflowRun
from app.repositories.audit import record_audit_event, record_workflow_event
from app.services.extraction.dates import (
    calculate_notice_deadline,
    classify_obligation_status,
    extract_dates_from_text,
    extract_notice_days,
    extract_payment_net_days,
)


def _emit(state: ObligationMonitoringState, node: str, event_type: str = "node_completed", payload: dict | None = None) -> None:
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


def _node_load_signed_contract(state: ObligationMonitoringState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    meta = tool_registry.execute("get_contract_metadata", rt.tool_ctx, {"contract_id": state["contract_id"]})
    clauses_res = tool_registry.execute("extract_structured_clauses", rt.tool_ctx, {"contract_id": state["contract_id"]})
    _emit(state, "load_signed_contract", payload={"clauses": len(clauses_res["clauses"])})
    return {
        "current_step": "load_signed_contract",
        "contract_metadata": meta,
        "extracted_clauses": clauses_res["clauses"],
    }


def _node_extract_obligations(state: ObligationMonitoringState) -> dict[str, Any]:
    meta = state.get("contract_metadata") or {}
    clauses = state.get("extracted_clauses", [])
    items: list[dict[str, Any]] = []

    expiry_str = meta.get("expiry_date")
    renewal_str = meta.get("renewal_date")

    for cl in clauses:
        text = cl.get("clause_text", "")
        low = text.lower()
        page = cl.get("page_number", 1)
        cid = cl.get("id")
        dates = extract_dates_from_text(text)

        # Payment obligation
        net_days = extract_payment_net_days(text)
        if net_days or "invoice" in low:
            due = dates[0][1].isoformat() if dates else None
            items.append(
                {
                    "clause_id": cid,
                    "title": f"Payment Obligation (Net {net_days[0]})" if net_days else "Invoice / Payment Obligation",
                    "description": f"Payment term identified in '{cl.get('section_title')}'.",
                    "category": "payment",
                    "responsible_party": "Customer / Buyer",
                    "raw_due_date": due,
                    "notice_days": None,
                    "source_clause": text[:240],
                    "source_page": page,
                    "priority": "high",
                }
            )

        # Termination notice / Renewal
        notice_days = extract_notice_days(text)
        if "renew" in low or ("terminat" in low and notice_days):
            base_date = renewal_str or expiry_str or (dates[0][1].isoformat() if dates else None)
            items.append(
                {
                    "clause_id": cid,
                    "title": "Auto-Renewal / Opt-Out Notice" if "renew" in low else "Termination Notice Window",
                    "description": f"Notice requirement ({notice_days} days) in '{cl.get('section_title')}'." if notice_days else f"Renewal obligation in '{cl.get('section_title')}'.",
                    "category": "renewal" if "renew" in low else "termination_notice",
                    "responsible_party": "Both Parties",
                    "raw_due_date": base_date,
                    "notice_days": notice_days,
                    "source_clause": text[:240],
                    "source_page": page,
                    "priority": "high",
                }
            )

        # Insurance
        if "insurance" in low and ("certificate" in low or "maintain" in low or "coverage" in low):
            items.append(
                {
                    "clause_id": cid,
                    "title": "Insurance Coverage Maintenance",
                    "description": f"Maintain required insurance policies per '{cl.get('section_title')}'.",
                    "category": "insurance",
                    "responsible_party": "Vendor / Provider",
                    "raw_due_date": dates[0][1].isoformat() if dates else expiry_str,
                    "notice_days": None,
                    "source_clause": text[:240],
                    "source_page": page,
                    "priority": "medium",
                }
            )

        # SLA / Reporting / Deliverables
        if re.search(r"\b(sla|uptime|quarterly report|monthly report|deliverable)\b", low):
            items.append(
                {
                    "clause_id": cid,
                    "title": "SLA / Reporting Commitment",
                    "description": f"Periodic service-level or reporting commitment in '{cl.get('section_title')}'.",
                    "category": "reporting" if "report" in low else "sla",
                    "responsible_party": "Vendor / Provider",
                    "raw_due_date": dates[0][1].isoformat() if dates else None,
                    "notice_days": None,
                    "source_clause": text[:240],
                    "source_page": page,
                    "priority": "medium",
                }
            )

        # Confidentiality survival
        if "confidential" in low and re.search(r"\b(\d+)\s+years?\b", low):
            items.append(
                {
                    "clause_id": cid,
                    "title": "Post-Termination Confidentiality",
                    "description": f"Ongoing confidentiality obligation per '{cl.get('section_title')}'.",
                    "category": "confidentiality",
                    "responsible_party": "Receiving Party",
                    "raw_due_date": expiry_str,
                    "notice_days": None,
                    "source_clause": text[:240],
                    "source_page": page,
                    "priority": "medium",
                }
            )

    _emit(state, "extract_obligations", payload={"extracted_count": len(items)})
    return {"current_step": "extract_obligations", "extracted_obligations": items}


def _node_verify_source_evidence(state: ObligationMonitoringState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    verified: list[dict[str, Any]] = []
    for item in state.get("extracted_obligations", []):
        check = tool_registry.execute(
            "verify_evidence_quote",
            rt.tool_ctx,
            {
                "contract_id": state["contract_id"],
                "evidence_quote": item.get("source_clause", "")[:120],
                "page_number": item.get("source_page"),
            },
        )
        v_status = "verified" if check["verified"] else "needs_verification"
        verified.append({**item, "verification_status": v_status, "source_page": check.get("actual_page", item.get("source_page"))})

    _emit(state, "verify_source_evidence", payload={"verified": sum(1 for x in verified if x["verification_status"] == "verified")})
    return {"current_step": "verify_source_evidence", "verified_obligations": verified}


def _node_calculate_deadlines(state: ObligationMonitoringState) -> dict[str, Any]:
    tasks: list[dict[str, Any]] = []
    for item in state.get("verified_obligations", []):
        raw_due = item.get("raw_due_date")
        notice_days = item.get("notice_days")
        due_date_val: str | None = None
        reminder_val: str | None = None

        if raw_due:
            try:
                parsed_due = date.fromisoformat(raw_due)
                if notice_days:
                    calc = calculate_notice_deadline(parsed_due, int(notice_days), reminder_lead_days=14)
                    due_date_val = calc["notice_deadline"]
                    reminder_val = calc["reminder_date"]
                else:
                    due_date_val = parsed_due.isoformat()
                    reminder_val = (parsed_due - timedelta(days=14)).isoformat()
            except ValueError:
                due_date_val = None

        status = classify_obligation_status(
            date.fromisoformat(due_date_val) if due_date_val else None,
            verification_status=item["verification_status"],
        )
        tasks.append(
            {
                **item,
                "due_date": due_date_val,
                "reminder_date": reminder_val,
                "status": status,
            }
        )
    _emit(state, "calculate_deadlines", payload={"tasks_count": len(tasks)})
    return {"current_step": "calculate_deadlines", "proposed_tasks": tasks}


def _node_request_approval(state: ObligationMonitoringState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    tasks = state.get("proposed_tasks", [])
    approval_id = state.get("approval_request_id")
    if not approval_id:
        req = ApprovalRequest(
            organization_id=rt.organization_id,
            workflow_id=rt.workflow_id,
            action_type="obligation_schedule_approval",
            requested_by=rt.user_id,
            payload_json={
                "contract_id": state["contract_id"],
                "proposed_obligations_count": len(tasks),
                "obligations_preview": [
                    {"title": t["title"], "due_date": t["due_date"], "verification_status": t["verification_status"]}
                    for t in tasks[:10]
                ],
            },
            approval_status="pending",
        )
        rt.db.add(req)
        wf = rt.db.get(WorkflowRun, rt.workflow_id)
        if wf:
            wf.status = "waiting_for_approval"
            wf.current_step = "request_approval"
        rt.db.commit()
        rt.db.refresh(req)
        approval_id = req.id
        _emit(state, "request_approval", event_type="approval_requested", payload={"approval_id": approval_id})

    decision_payload = interrupt(
        {
            "approval_id": approval_id,
            "workflow_id": rt.workflow_id,
            "message": f"Approve {len(tasks)} extracted obligation(s) for active monitoring.",
        }
    )
    decision = "approved"
    if isinstance(decision_payload, dict):
        decision = str(decision_payload.get("decision", "approved")).lower()
    return {"current_step": "request_approval", "approval_request_id": approval_id, "approval_status": decision}


def _node_persist_obligations(state: ObligationMonitoringState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    tasks = state.get("proposed_tasks", [])
    approved = state.get("approval_status") == "approved"
    created_ids: list[str] = []

    if approved:
        contract = rt.db.get(Contract, state["contract_id"])
        for t in tasks:
            ob = Obligation(
                organization_id=rt.organization_id,
                contract_id=state["contract_id"],
                clause_id=t.get("clause_id"),
                title=t["title"][:250],
                description=t.get("description", ""),
                category=t.get("category", "general"),
                responsible_party=t.get("responsible_party"),
                due_date=date.fromisoformat(t["due_date"]) if t.get("due_date") else None,
                reminder_date=date.fromisoformat(t["reminder_date"]) if t.get("reminder_date") else None,
                priority=t.get("priority", "medium"),
                status=t.get("status", "needs_verification"),
                source_clause=t.get("source_clause"),
                source_page=t.get("source_page"),
                verification_status=t.get("verification_status", "needs_verification"),
            )
            rt.db.add(ob)
            rt.db.flush()
            created_ids.append(ob.id)
        if contract:
            record_audit_event(
                rt.db,
                organization_id=rt.organization_id,
                user_id=rt.user_id,
                action="obligations.persisted",
                resource_type="contract",
                resource_id=contract.id,
                metadata={"count": len(created_ids)},
            )

    out = {"created_obligation_ids": created_ids, "count": len(created_ids), "approved": approved}
    wf = rt.db.get(WorkflowRun, rt.workflow_id)
    if wf:
        wf.status = "completed" if approved else "cancelled"
        wf.current_step = "persist_obligations"
        wf.output_json = out
        wf.completed_at = datetime.now(timezone.utc)
    rt.db.commit()
    _emit(state, "persist_obligations", event_type="workflow_completed", payload=out)
    return {"current_step": "persist_obligations", "final_output": out}


def build_obligation_monitoring_graph(checkpointer):
    graph = StateGraph(ObligationMonitoringState)
    graph.add_node("load_signed_contract", _node_load_signed_contract)
    graph.add_node("extract_obligations", _node_extract_obligations)
    graph.add_node("verify_source_evidence", _node_verify_source_evidence)
    graph.add_node("calculate_deadlines", _node_calculate_deadlines)
    graph.add_node("request_approval", _node_request_approval)
    graph.add_node("persist_obligations", _node_persist_obligations)

    graph.add_edge(START, "load_signed_contract")
    graph.add_edge("load_signed_contract", "extract_obligations")
    graph.add_edge("extract_obligations", "verify_source_evidence")
    graph.add_edge("verify_source_evidence", "calculate_deadlines")
    graph.add_edge("calculate_deadlines", "request_approval")
    graph.add_edge("request_approval", "persist_obligations")
    graph.add_edge("persist_obligations", END)
    return graph.compile(checkpointer=checkpointer)
