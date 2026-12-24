from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import delete, select

from app.agents.prompts.templates import RISK_ANALYSIS_SYSTEM, build_risk_prompt
from app.agents.runtime import get_runtime, parse_json_safely
from app.agents.states.schemas import ContractReviewState
from app.agents.tools.registry import tool_registry
from app.models.entities import ApprovalRequest, Contract, ReviewFinding, WorkflowRun
from app.repositories.audit import record_audit_event, record_workflow_event
from app.services.extraction.dates import extract_payment_net_days
from app.services.llm.base import LLMProviderError, LLMRequest
from app.services.risk_detector import evaluate_clause_rules

logger = logging.getLogger(__name__)

# Required clause types checked for missing-clause findings per contract category
EXPECTED_CLAUSES_BY_TYPE: dict[str, list[str]] = {
    "vendor_agreement": ["payment_terms", "termination", "confidentiality", "limitation_of_liability", "indemnification", "governing_law"],
    "saas_agreement": ["payment_terms", "termination", "data_protection", "sla", "limitation_of_liability", "confidentiality"],
    "service_agreement": ["scope_of_services", "payment_terms", "termination", "intellectual_property", "limitation_of_liability"],
    "nda": ["confidentiality", "termination", "governing_law"],
    "employment_agreement": ["payment_terms", "termination", "confidentiality", "intellectual_property"],
    "other": ["termination", "confidentiality", "governing_law"],
}


def _emit(state: ContractReviewState, node: str, event_type: str = "node_completed", payload: dict | None = None) -> None:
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


def _node_validate_request(state: ContractReviewState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    meta = tool_registry.execute(
        "get_contract_metadata", rt.tool_ctx, {"contract_id": state["contract_id"]}
    )
    _emit(state, "validate_request", payload={"contract_title": meta["title"]})
    return {"current_step": "validate_request", "contract_metadata": meta}


def _node_load_contract(state: ContractReviewState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    clauses_res = tool_registry.execute(
        "extract_structured_clauses", rt.tool_ctx, {"contract_id": state["contract_id"]}
    )
    clauses = clauses_res["clauses"]
    if not clauses:
        raise ValueError("Contract has no parsed clauses available for review.")
    _emit(state, "load_contract", payload={"clause_count": len(clauses)})
    return {"current_step": "load_contract", "extracted_clauses": clauses}


def _node_classify_contract(state: ContractReviewState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    cls = tool_registry.execute(
        "classify_contract_type", rt.tool_ctx, {"contract_id": state["contract_id"]}
    )
    _emit(state, "classify_contract", payload=cls)
    return {"current_step": "classify_contract", "classification": cls}


def _node_extract_clauses(state: ContractReviewState) -> dict[str, Any]:
    clauses = state.get("extracted_clauses", [])
    cls_type = (state.get("classification") or {}).get("contract_type", "other")
    present_types = {c.get("clause_type", "general") for c in clauses}
    expected = EXPECTED_CLAUSES_BY_TYPE.get(cls_type, EXPECTED_CLAUSES_BY_TYPE["other"])
    missing = [t for t in expected if t not in present_types]
    _emit(
        state,
        "extract_clauses",
        payload={"clauses_loaded": len(clauses), "missing_clauses": missing},
    )
    return {"current_step": "extract_clauses", "missing_clauses": missing}


def _node_retrieve_playbook(state: ContractReviewState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    cls_type = (state.get("classification") or {}).get("contract_type", "other")
    pb = tool_registry.execute(
        "get_company_playbook", rt.tool_ctx, {"contract_type": cls_type}
    )
    _emit(
        state,
        "retrieve_playbook",
        payload={"playbook_count": pb["playbook_count"], "rules_loaded": len(pb["rules"])},
    )
    return {"current_step": "retrieve_playbook", "retrieved_policies": pb["rules"]}


def _node_analyse_risks(state: ContractReviewState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    clauses = state.get("extracted_clauses", [])
    policies = state.get("retrieved_policies", [])
    missing = state.get("missing_clauses", [])
    findings: list[dict[str, Any]] = []
    errors = list(state.get("error_messages", []))

    # 1. Deterministic explainable risk rules on every clause
    all_net_days: set[int] = set()
    for cl in clauses:
        text = cl.get("clause_text", "")
        title = cl.get("section_title") or ""
        all_net_days.update(extract_payment_net_days(text))
        for hit in evaluate_clause_rules(text, title):
            findings.append(
                {
                    "clause_id": cl.get("id"),
                    "clause_title": title,
                    "category": hit["category"],
                    "severity": hit["severity"],
                    "description": hit["description"],
                    "evidence_text": hit["evidence_text"],
                    "page_number": cl.get("page_number", 1),
                    "related_policy_id": None,
                    "suggested_action": hit["suggested_action"],
                    "confidence": hit["confidence"],
                    "detected_by": "rules",
                    "verification_status": "pending",
                }
            )

    # 2. Conflicting payment term detection across clauses
    if len(all_net_days) > 1:
        terms = ", ".join(f"Net {d}" for d in sorted(all_net_days))
        first_pay = next((c for c in clauses if extract_payment_net_days(c.get("clause_text", ""))), clauses[0])
        findings.append(
            {
                "clause_id": first_pay.get("id"),
                "clause_title": first_pay.get("section_title"),
                "category": "payment_terms_conflict",
                "severity": "high",
                "description": f"Potential contractual risk: conflicting payment terms ({terms}) detected across clauses.",
                "evidence_text": first_pay.get("clause_text", "")[:220],
                "page_number": first_pay.get("page_number", 1),
                "related_policy_id": None,
                "suggested_action": "Reconcile payment timelines so a single consistent Net period applies across the agreement.",
                "confidence": 0.92,
                "detected_by": "rules",
                "verification_status": "pending",
            }
        )

    # 3. Missing clauses
    for m_type in missing:
        findings.append(
            {
                "clause_id": None,
                "clause_title": f"Missing: {m_type.replace('_', ' ').title()}",
                "category": f"missing_{m_type}",
                "severity": "high" if m_type in {"limitation_of_liability", "termination", "data_protection"} else "medium",
                "description": f"No explicit '{m_type.replace('_', ' ')}' clause was detected in this document.",
                "evidence_text": "",
                "page_number": None,
                "related_policy_id": None,
                "suggested_action": f"Add a standard '{m_type.replace('_', ' ')}' provision aligned with company policy.",
                "confidence": 0.75,
                "detected_by": "rules",
                "verification_status": "pending",
            }
        )

    # 4. Company playbook comparison
    for rule in policies:
        r_type = (rule.get("clause_type") or "").lower()
        r_name = rule.get("rule_name", "")
        r_cond = rule.get("expected_condition", "")
        matching_clauses = [c for c in clauses if c.get("clause_type") == r_type]
        if r_type and r_type != "general" and not matching_clauses:
            findings.append(
                {
                    "clause_id": None,
                    "clause_title": f"Playbook Gap: {r_name}",
                    "category": f"policy_{r_type}",
                    "severity": rule.get("severity", "medium"),
                    "description": f"Company policy '{r_name}' expects: {r_cond}",
                    "evidence_text": "",
                    "page_number": None,
                    "related_policy_id": rule.get("id"),
                    "suggested_action": rule.get("preferred_wording") or f"Ensure contract addresses: {r_cond}",
                    "confidence": 0.80,
                    "detected_by": "policy",
                    "verification_status": "pending",
                }
            )
        elif matching_clauses:
            # Attach policy link to any clause-level finding sharing the clause_type/id
            for f in findings:
                if f.get("related_policy_id") is None and f.get("clause_id") in {c.get("id") for c in matching_clauses}:
                    f["related_policy_id"] = rule.get("id")
            # Specific policy check for Net 30 payment rules
            if "30" in r_cond and r_type == "payment_terms":
                for mc in matching_clauses:
                    nets = extract_payment_net_days(mc.get("clause_text", ""))
                    if any(n < 30 for n in nets):
                        findings.append(
                            {
                                "clause_id": mc.get("id"),
                                "clause_title": mc.get("section_title"),
                                "category": "policy_payment_terms",
                                "severity": rule.get("severity", "high"),
                                "description": f"Policy '{r_name}' deviation: found Net {min(nets)} (< Net 30).",
                                "evidence_text": mc.get("clause_text", "")[:220],
                                "page_number": mc.get("page_number", 1),
                                "related_policy_id": rule.get("id"),
                                "suggested_action": rule.get("preferred_wording") or "Request Net 30 payment terms.",
                                "confidence": 0.91,
                                "detected_by": "policy",
                                "verification_status": "pending",
                            }
                        )

    # 5. Optional LLM semantic risk sweep (only if provider is configured; respects privacy gate)
    if rt.llm_router.primary.is_configured():
        try:
            resp = rt.llm_router.generate(
                LLMRequest(
                    system_prompt=RISK_ANALYSIS_SYSTEM,
                    user_prompt=build_risk_prompt(clauses, policies),
                    temperature=0.0,
                    json_mode=True,
                ),
                db=rt.db,
                organization_id=rt.organization_id,
                workflow_id=rt.workflow_id,
            )
            if not resp.is_mock:
                parsed = parse_json_safely(resp.content)
                if isinstance(parsed, list):
                    for item in parsed[:15]:
                        if isinstance(item, dict) and item.get("description"):
                            findings.append(
                                {
                                    "clause_id": item.get("clause_id"),
                                    "clause_title": item.get("category", "AI Finding"),
                                    "category": str(item.get("category", "general")),
                                    "severity": str(item.get("severity", "medium")).lower(),
                                    "description": str(item.get("description")),
                                    "evidence_text": str(item.get("evidence_text", "")),
                                    "page_number": item.get("page_number"),
                                    "related_policy_id": None,
                                    "suggested_action": str(item.get("suggested_action", "")),
                                    "confidence": float(item.get("confidence", 0.7)),
                                    "detected_by": "llm",
                                    "verification_status": "pending",
                                }
                            )
        except (LLMProviderError, ValueError, TypeError) as exc:
            msg = f"LLM risk analysis skipped/unavailable: {type(exc).__name__}"
            logger.warning(msg)
            errors.append(msg)

    _emit(state, "analyse_risks", payload={"raw_findings": len(findings)})
    return {"current_step": "analyse_risks", "risk_findings": findings, "error_messages": errors}


def _node_verify_findings(state: ContractReviewState) -> dict[str, Any]:
    """
    Compulsory evidence verifier:
      - Verifies every cited quote actually exists verbatim in the stored contract clauses
      - Validates cited page number matches the actual source page
      - Rejects or downgrades unsupported findings instead of rubber-stamping them
    """
    rt = get_runtime(state["workflow_id"])
    findings = state.get("risk_findings", [])
    verified: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []

    for f in findings:
        ev = (f.get("evidence_text") or "").strip()
        is_missing_type = str(f.get("category", "")).startswith(("missing_", "policy_")) and not ev
        if is_missing_type:
            f_copy = {**f, "verification_status": "verified"}
            verified.append(f_copy)
            continue

        check = tool_registry.execute(
            "verify_evidence_quote",
            rt.tool_ctx,
            {
                "contract_id": state["contract_id"],
                "evidence_quote": ev,
                "page_number": f.get("page_number"),
            },
        )
        if check["verified"]:
            status = "verified" if check.get("page_match", True) else "downgraded"
            f_copy = {
                **f,
                "page_number": check.get("actual_page", f.get("page_number")),
                "clause_id": check.get("clause_id", f.get("clause_id")),
                "verification_status": status,
            }
            if status == "downgraded":
                f_copy["confidence"] = round(max(0.4, float(f.get("confidence", 0.7)) - 0.15), 2)
            verified.append(f_copy)
        else:
            issues.append({"finding": f.get("category"), "reason": check.get("reason")})
            # Keep downgraded findings with lower confidence only if rule-based; reject fabricated LLM quotes
            if f.get("detected_by") == "llm":
                verified.append({**f, "verification_status": "rejected", "confidence": 0.2})
            else:
                verified.append({**f, "verification_status": "downgraded", "confidence": 0.5})

    retries = int(state.get("retry_count", 0))
    recovery_needed = len(issues) > 0 and retries < 2

    _emit(
        state,
        "verify_findings",
        payload={
            "total": len(verified),
            "verified": sum(1 for x in verified if x["verification_status"] == "verified"),
            "downgraded": sum(1 for x in verified if x["verification_status"] == "downgraded"),
            "rejected": sum(1 for x in verified if x["verification_status"] == "rejected"),
            "recovery_needed": recovery_needed,
        },
    )
    return {
        "current_step": "verify_findings",
        "verified_findings": verified,
        "verification_issues": issues,
        "recovery_needed": recovery_needed,
    }


def _node_targeted_recovery(state: ContractReviewState) -> dict[str, Any]:
    """Bounded targeted recovery (max 2 attempts): re-grounds missing/mismatched quotes from source clauses."""
    clauses = state.get("extracted_clauses", [])
    findings = state.get("verified_findings", [])
    retries = int(state.get("retry_count", 0)) + 1
    fixed_findings: list[dict[str, Any]] = []

    for f in findings:
        if f.get("verification_status") in {"downgraded", "rejected"}:
            cat_words = re.sub(r"[_\-]+", " ", str(f.get("category", ""))).lower().split()
            matched_cl = next(
                (
                    c
                    for c in clauses
                    if any(w in (c.get("clause_text", "").lower() + " " + (c.get("section_title") or "").lower()) for w in cat_words if len(w) > 3)
                ),
                None,
            )
            if matched_cl:
                fixed_findings.append(
                    {
                        **f,
                        "clause_id": matched_cl["id"],
                        "page_number": matched_cl["page_number"],
                        "evidence_text": matched_cl["clause_text"][:220].strip(),
                        "verification_status": "pending",
                    }
                )
                continue
        fixed_findings.append(f)

    _emit(state, "targeted_recovery", payload={"retry_count": retries})
    return {
        "current_step": "targeted_recovery",
        "risk_findings": fixed_findings,
        "retry_count": retries,
        "recovery_needed": False,
    }


def _route_after_verification(state: ContractReviewState) -> str:
    if state.get("recovery_needed") and int(state.get("retry_count", 0)) < 2:
        return "targeted_recovery"
    return "human_review_interrupt"


def _node_human_review_interrupt(state: ContractReviewState) -> dict[str, Any]:
    """
    Creates a persistent ApprovalRequest and pauses the LangGraph execution using interrupt().
    Resumes cleanly via Command(resume={"decision": "approved"|"rejected", "comment": "..."})
    without re-running earlier nodes!
    """
    rt = get_runtime(state["workflow_id"])
    findings = state.get("verified_findings", [])
    high_or_crit = sum(
        1
        for f in findings
        if f.get("severity") in {"critical", "high"} and f.get("verification_status") != "rejected"
    )

    # Create approval record once (idempotent if already created before interrupt)
    approval_id = state.get("approval_request_id")
    if not approval_id:
        existing = rt.db.scalar(
            select(ApprovalRequest).where(
                ApprovalRequest.workflow_id == rt.workflow_id,
                ApprovalRequest.organization_id == rt.organization_id,
            )
        )
        if existing:
            approval_id = existing.id
        else:
            req = ApprovalRequest(
                organization_id=rt.organization_id,
                workflow_id=rt.workflow_id,
                action_type="contract_review_signoff",
                requested_by=rt.user_id,
                payload_json={
                    "contract_id": state["contract_id"],
                    "contract_title": (state.get("contract_metadata") or {}).get("title"),
                    "total_findings": len(findings),
                    "high_or_critical_findings": high_or_crit,
                    "missing_clauses": state.get("missing_clauses", []),
                },
                approval_status="pending",
            )
            rt.db.add(req)
            wf = rt.db.get(WorkflowRun, rt.workflow_id)
            if wf:
                wf.status = "waiting_for_approval"
                wf.current_step = "human_review_interrupt"
            contract = rt.db.get(Contract, state["contract_id"])
            if contract:
                contract.status = "waiting_approval"
            rt.db.commit()
            rt.db.refresh(req)
            approval_id = req.id
            _emit(
                state,
                "human_review_interrupt",
                event_type="approval_requested",
                payload={"approval_id": approval_id, "high_or_critical": high_or_crit},
            )

    decision_payload = interrupt(
        {
            "approval_id": approval_id,
            "workflow_id": rt.workflow_id,
            "contract_id": state["contract_id"],
            "message": "Review findings are ready for human approval before finalizing the report.",
            "high_or_critical_findings": high_or_crit,
        }
    )

    decision = "approved"
    comment = ""
    if isinstance(decision_payload, dict):
        decision = str(decision_payload.get("decision", "approved")).lower()
        comment = str(decision_payload.get("comment", ""))
    elif isinstance(decision_payload, str):
        decision = decision_payload.lower()

    return {
        "current_step": "human_review_interrupt",
        "approval_request_id": approval_id,
        "approval_status": decision,
        "reviewer_comment": comment,
    }


def _node_generate_report(state: ContractReviewState) -> dict[str, Any]:
    findings = state.get("verified_findings", [])
    active_findings = [f for f in findings if f.get("verification_status") != "rejected"]
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "informational": 0}
    for f in active_findings:
        sev = f.get("severity", "low")
        counts[sev] = counts.get(sev, 0) + 1

    overall = "low"
    if counts["critical"] > 0:
        overall = "critical"
    elif counts["high"] > 0:
        overall = "high"
    elif counts["medium"] > 0:
        overall = "medium"

    approval_status = state.get("approval_status", "approved")
    meta = state.get("contract_metadata") or {}
    report = {
        "contract_overview": {
            "contract_id": state["contract_id"],
            "title": meta.get("title"),
            "contract_type": (state.get("classification") or {}).get("contract_type", meta.get("contract_type")),
            "parties": (meta.get("metadata") or {}).get("parties", []),
            "effective_date": meta.get("effective_date"),
            "expiry_date": meta.get("expiry_date"),
            "renewal_date": meta.get("renewal_date"),
            "payment_terms": (meta.get("metadata") or {}).get("payment_terms"),
        },
        "risk_summary": {"overall_risk": overall, "counts": counts, "total_findings": len(active_findings)},
        "critical_findings": [f for f in active_findings if f.get("severity") == "critical"],
        "high_priority_findings": [f for f in active_findings if f.get("severity") == "high"],
        "medium_and_low_findings": [f for f in active_findings if f.get("severity") in {"medium", "low", "informational"}],
        "missing_clauses": state.get("missing_clauses", []),
        "rejected_unverified_count": sum(1 for f in findings if f.get("verification_status") == "rejected"),
        "approval_status": approval_status,
        "reviewer_comment": state.get("reviewer_comment"),
        "disclaimer": "Automated analysis support only — potential contractual risks require review by qualified legal counsel.",
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    _emit(state, "generate_report", payload={"overall_risk": overall, "approval_status": approval_status})
    return {"current_step": "generate_report", "final_output": report}


def _node_persist_results(state: ContractReviewState) -> dict[str, Any]:
    rt = get_runtime(state["workflow_id"])
    findings = state.get("verified_findings", [])
    report = state.get("final_output") or {}

    # Replace findings for this workflow idempotently
    rt.db.execute(
        delete(ReviewFinding).where(
            ReviewFinding.workflow_id == rt.workflow_id,
            ReviewFinding.organization_id == rt.organization_id,
        )
    )
    for f in findings:
        rt.db.add(
            ReviewFinding(
                organization_id=rt.organization_id,
                contract_id=state["contract_id"],
                workflow_id=rt.workflow_id,
                clause_id=f.get("clause_id") if isinstance(f.get("clause_id"), str) and len(str(f.get("clause_id"))) == 36 else None,
                category=str(f.get("category", "general"))[:100],
                severity=str(f.get("severity", "medium")).lower()[:32],
                description=str(f.get("description", "")),
                evidence_text=str(f.get("evidence_text", "")),
                page_number=f.get("page_number"),
                related_policy_id=f.get("related_policy_id"),
                suggested_action=str(f.get("suggested_action", "")),
                confidence=float(f.get("confidence", 0.75)),
                verification_status=str(f.get("verification_status", "pending")),
                detected_by=str(f.get("detected_by", "hybrid")),
            )
        )

    contract = rt.db.get(Contract, state["contract_id"])
    if contract:
        overall = (report.get("risk_summary") or {}).get("overall_risk")
        if overall:
            contract.risk_level = overall
        contract.contract_type = (state.get("classification") or {}).get("contract_type") or contract.contract_type
        contract.status = "reviewed" if state.get("approval_status") == "approved" else "archived"

    wf = rt.db.get(WorkflowRun, rt.workflow_id)
    if wf:
        wf.status = "completed" if state.get("approval_status") != "rejected" else "cancelled"
        wf.current_step = "persist_results"
        wf.output_json = report
        wf.completed_at = datetime.now(timezone.utc)
        if state.get("error_messages"):
            wf.error_message = "; ".join(state["error_messages"][:5])

    record_audit_event(
        rt.db,
        organization_id=rt.organization_id,
        user_id=rt.user_id,
        action="workflow.contract_review.completed",
        resource_type="contract",
        resource_id=state["contract_id"],
        metadata={"workflow_id": rt.workflow_id, "approval_status": state.get("approval_status")},
    )
    rt.db.commit()
    _emit(state, "persist_results", event_type="workflow_completed", payload={"status": wf.status if wf else "completed"})
    return {"current_step": "persist_results"}


def build_contract_review_graph(checkpointer):
    graph = StateGraph(ContractReviewState)
    graph.add_node("validate_request", _node_validate_request)
    graph.add_node("load_contract", _node_load_contract)
    graph.add_node("classify_contract", _node_classify_contract)
    graph.add_node("extract_clauses", _node_extract_clauses)
    graph.add_node("retrieve_playbook", _node_retrieve_playbook)
    graph.add_node("analyse_risks", _node_analyse_risks)
    graph.add_node("verify_findings", _node_verify_findings)
    graph.add_node("targeted_recovery", _node_targeted_recovery)
    graph.add_node("human_review_interrupt", _node_human_review_interrupt)
    graph.add_node("generate_report", _node_generate_report)
    graph.add_node("persist_results", _node_persist_results)

    graph.add_edge(START, "validate_request")
    graph.add_edge("validate_request", "load_contract")
    graph.add_edge("load_contract", "classify_contract")
    graph.add_edge("classify_contract", "extract_clauses")
    graph.add_edge("extract_clauses", "retrieve_playbook")
    graph.add_edge("retrieve_playbook", "analyse_risks")
    graph.add_edge("analyse_risks", "verify_findings")
    graph.add_conditional_edges(
        "verify_findings",
        _route_after_verification,
        {
            "targeted_recovery": "targeted_recovery",
            "human_review_interrupt": "human_review_interrupt",
        },
    )
    graph.add_edge("targeted_recovery", "verify_findings")
    graph.add_edge("human_review_interrupt", "generate_report")
    graph.add_edge("generate_report", "persist_results")
    graph.add_edge("persist_results", END)

    return graph.compile(checkpointer=checkpointer)
