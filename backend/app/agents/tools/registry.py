from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Callable

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.security import APPROVER_ROLES, EDITOR_ROLES, has_role
from app.models.entities import (
    ApprovalRequest,
    AuditLog,
    ClauseRecord,
    Contract,
    EmailDraft,
    Obligation,
    PolicyPlaybook,
    PolicyRule,
    ReviewFinding,
    WorkflowEvent,
    WorkflowRun,
)
from app.repositories.audit import record_audit_event, record_workflow_event
from app.services.comparison.diff_engine import compare_clause_sets
from app.services.extraction.dates import calculate_notice_deadline as calc_deadline_fn
from app.services.extraction.metadata import classify_contract_deterministic
from app.services.negotiation.redline import build_redline_docx
from app.services.retrieval.hybrid import HybridRetriever

logger = logging.getLogger(__name__)


@dataclass
class ToolContext:
    """Trusted server-derived context. The LLM can NEVER override organization_id or user_id."""

    db: Session
    organization_id: str
    user_id: str
    role: str
    workflow_id: str | None = None
    max_tool_calls: int = 40
    calls_made: int = 0


@dataclass
class RegisteredTool:
    name: str
    category: str
    description: str
    input_schema: type[BaseModel]
    required_roles: set[str] | None
    handler: Callable[[ToolContext, BaseModel], dict[str, Any]]
    idempotent: bool = True


# ── Typed Tool Input Schemas ───────────────────────────────────────────────

class ContractIdInput(BaseModel):
    contract_id: str


class ClauseIdInput(BaseModel):
    clause_id: str


class PageLookupInput(BaseModel):
    contract_id: str
    page_number: int = Field(ge=1)


class SearchContractInput(BaseModel):
    contract_id: str
    query: str
    top_k: int = Field(default=5, ge=1, le=20)


class CompareVersionsInput(BaseModel):
    original_contract_id: str
    revised_contract_id: str


class PolicySearchInput(BaseModel):
    query: str
    contract_type: str | None = None


class PlaybookLookupInput(BaseModel):
    contract_type: str | None = None


class PolicyRuleIdInput(BaseModel):
    policy_rule_id: str


class CompareClausePolicyInput(BaseModel):
    clause_text: str
    policy_rule_id: str


class VerifyEvidenceInput(BaseModel):
    contract_id: str
    evidence_quote: str
    page_number: int | None = None


class DeadlineCalcInput(BaseModel):
    expiry_date: str
    notice_days: int = Field(ge=0, le=365)
    reminder_lead_days: int = Field(default=14, ge=0, le=180)


class ProposedObligationInput(BaseModel):
    contract_id: str
    title: str
    description: str = ""
    category: str = "general"
    due_date: str | None = None
    reminder_date: str | None = None
    responsible_party: str | None = None
    source_clause: str | None = None
    source_page: int | None = None
    priority: str = "medium"
    verification_status: str = "needs_verification"


class EmptyInput(BaseModel):
    pass


class CompleteObligationInput(BaseModel):
    obligation_id: str


class DraftEmailInput(BaseModel):
    contract_id: str
    subject: str
    body: str
    recipients: list[str] = Field(default_factory=list)
    supporting_findings: list[dict[str, Any]] = Field(default_factory=list)


class ApprovalRequestInput(BaseModel):
    workflow_id: str
    action_type: str
    payload: dict[str, Any] = Field(default_factory=dict)


class WorkflowIdInput(BaseModel):
    workflow_id: str


class ApprovalIdInput(BaseModel):
    approval_id: str


class RedlineInput(BaseModel):
    contract_id: str
    proposals: list[dict[str, Any]]


class AuditQueryInput(BaseModel):
    limit: int = Field(default=50, ge=1, le=200)


class ToolExecutionRecordInput(BaseModel):
    workflow_id: str
    tool_name: str
    status: str = "ok"
    summary: dict[str, Any] = Field(default_factory=dict)


# ── Tool Registry ──────────────────────────────────────────────────────────

class ToolRegistry:
    """
    Centralized typed tool registry with:
      - Schema validation via Pydantic v2
      - Python-enforced RBAC & tenant isolation (LLM cannot pass organization_id)
      - Execution step caps & audit event logging
      - Strictly NO arbitrary SQL, shell, Python exec, or unrestricted FS tools.
    """

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool) -> None:
        self._tools[tool.name] = tool

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t.name,
                "category": t.category,
                "description": t.description,
                "idempotent": t.idempotent,
                "input_schema": t.input_schema.model_json_schema(),
            }
            for t in self._tools.values()
        ]

    def execute(self, name: str, ctx: ToolContext, raw_args: dict[str, Any]) -> dict[str, Any]:
        tool = self._tools.get(name)
        if not tool:
            raise NotFoundError(f"Tool '{name}' is not registered.")
        if ctx.calls_made >= ctx.max_tool_calls:
            raise ForbiddenError(f"Maximum tool call limit ({ctx.max_tool_calls}) exceeded.")
        if tool.required_roles and not has_role(ctx.role, tool.required_roles):
            raise ForbiddenError(f"Role '{ctx.role}' is not permitted to invoke tool '{name}'.")

        validated = tool.input_schema.model_validate(raw_args)
        ctx.calls_made += 1

        try:
            result = tool.handler(ctx, validated)
            if ctx.workflow_id and name != "record_tool_execution":
                record_workflow_event(
                    ctx.db,
                    organization_id=ctx.organization_id,
                    workflow_id=ctx.workflow_id,
                    event_type="tool_called",
                    node_name=name,
                    payload={"status": "ok", "category": tool.category},
                    commit=False,
                )
            return result
        except Exception as exc:
            if ctx.workflow_id:
                record_workflow_event(
                    ctx.db,
                    organization_id=ctx.organization_id,
                    workflow_id=ctx.workflow_id,
                    event_type="tool_failed",
                    node_name=name,
                    payload={"error_type": type(exc).__name__},
                    commit=False,
                )
            raise


# ── Tool Handlers (Tenant-Isolated!) ───────────────────────────────────────

def _get_contract(ctx: ToolContext, contract_id: str) -> Contract:
    c = ctx.db.scalar(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.organization_id == ctx.organization_id,
        )
    )
    if not c:
        raise NotFoundError("Contract not found in your organization.")
    return c


def _h_get_contract_metadata(ctx: ToolContext, args: ContractIdInput) -> dict[str, Any]:
    c = _get_contract(ctx, args.contract_id)
    return {
        "id": c.id,
        "title": c.title,
        "contract_type": c.contract_type,
        "counterparty": c.counterparty,
        "effective_date": c.effective_date.isoformat() if c.effective_date else None,
        "expiry_date": c.expiry_date.isoformat() if c.expiry_date else None,
        "renewal_date": c.renewal_date.isoformat() if c.renewal_date else None,
        "status": c.status,
        "risk_level": c.risk_level,
        "page_count": c.page_count,
        "metadata": c.metadata_json,
    }


def _h_extract_document_text(ctx: ToolContext, args: ContractIdInput) -> dict[str, Any]:
    _get_contract(ctx, args.contract_id)
    clauses = list(
        ctx.db.scalars(
            select(ClauseRecord)
            .where(
                ClauseRecord.contract_id == args.contract_id,
                ClauseRecord.organization_id == ctx.organization_id,
            )
            .order_by(ClauseRecord.page_number, ClauseRecord.created_at)
        )
    )
    text = "\n\n".join(f"[Page {cl.page_number} | {cl.section_title}]\n{cl.clause_text}" for cl in clauses)
    return {"contract_id": args.contract_id, "char_count": len(text), "text": text[:30000]}


def _h_search_contract_clauses(ctx: ToolContext, args: SearchContractInput) -> dict[str, Any]:
    _get_contract(ctx, args.contract_id)
    hits = HybridRetriever().search(
        ctx.db,
        organization_id=ctx.organization_id,
        query=args.query,
        contract_id=args.contract_id,
        top_k=args.top_k,
    )
    return {
        "hits": [
            {
                "chunk_id": h.chunk_id,
                "page_number": h.page_number,
                "section_title": h.section_title,
                "content": h.content,
                "score": h.score,
            }
            for h in hits
        ]
    }


def _h_get_clause_by_id(ctx: ToolContext, args: ClauseIdInput) -> dict[str, Any]:
    cl = ctx.db.scalar(
        select(ClauseRecord).where(
            ClauseRecord.id == args.clause_id,
            ClauseRecord.organization_id == ctx.organization_id,
        )
    )
    if not cl:
        raise NotFoundError("Clause not found.")
    return {
        "id": cl.id,
        "contract_id": cl.contract_id,
        "clause_type": cl.clause_type,
        "section_title": cl.section_title,
        "clause_text": cl.clause_text,
        "page_number": cl.page_number,
        "confidence": cl.confidence,
    }


def _h_get_document_page(ctx: ToolContext, args: PageLookupInput) -> dict[str, Any]:
    _get_contract(ctx, args.contract_id)
    clauses = list(
        ctx.db.scalars(
            select(ClauseRecord).where(
                ClauseRecord.contract_id == args.contract_id,
                ClauseRecord.organization_id == ctx.organization_id,
                ClauseRecord.page_number == args.page_number,
            )
        )
    )
    return {
        "contract_id": args.contract_id,
        "page_number": args.page_number,
        "sections": [{"title": c.section_title, "text": c.clause_text} for c in clauses],
    }


def _h_compare_contract_versions(ctx: ToolContext, args: CompareVersionsInput) -> dict[str, Any]:
    _get_contract(ctx, args.original_contract_id)
    _get_contract(ctx, args.revised_contract_id)
    orig = [
        {
            "section_title": c.section_title,
            "clause_text": c.clause_text,
            "page_number": c.page_number,
        }
        for c in ctx.db.scalars(
            select(ClauseRecord).where(
                ClauseRecord.contract_id == args.original_contract_id,
                ClauseRecord.organization_id == ctx.organization_id,
            )
        )
    ]
    rev = [
        {
            "section_title": c.section_title,
            "clause_text": c.clause_text,
            "page_number": c.page_number,
        }
        for c in ctx.db.scalars(
            select(ClauseRecord).where(
                ClauseRecord.contract_id == args.revised_contract_id,
                ClauseRecord.organization_id == ctx.organization_id,
            )
        )
    ]
    diffs = compare_clause_sets(orig, rev)
    return {"diffs": [d.__dict__ for d in diffs]}


def _h_get_company_playbook(ctx: ToolContext, args: PlaybookLookupInput) -> dict[str, Any]:
    stmt = select(PolicyPlaybook).where(
        PolicyPlaybook.organization_id == ctx.organization_id,
        PolicyPlaybook.status == "approved",
    )
    playbooks = list(ctx.db.scalars(stmt))
    if args.contract_type:
        playbooks = [
            p for p in playbooks if p.contract_type in {"all", args.contract_type}
        ]
    rules_out: list[dict[str, Any]] = []
    for pb in playbooks:
        rules = list(
            ctx.db.scalars(
                select(PolicyRule).where(
                    PolicyRule.playbook_id == pb.id,
                    PolicyRule.organization_id == ctx.organization_id,
                    PolicyRule.status == "approved",
                )
            )
        )
        for r in rules:
            rules_out.append(
                {
                    "id": r.id,
                    "playbook_id": pb.id,
                    "playbook_title": pb.title,
                    "rule_name": r.rule_name,
                    "rule_description": r.rule_description,
                    "expected_condition": r.expected_condition,
                    "clause_type": r.clause_type,
                    "severity": r.severity,
                    "preferred_wording": r.preferred_wording,
                }
            )
    return {"playbook_count": len(playbooks), "rules": rules_out}


def _h_search_policy_knowledge(ctx: ToolContext, args: PolicySearchInput) -> dict[str, Any]:
    all_rules = _h_get_company_playbook(ctx, PlaybookLookupInput(contract_type=args.contract_type))["rules"]
    q_words = set(args.query.lower().split())
    scored = []
    for r in all_rules:
        hay = f"{r['rule_name']} {r['rule_description']} {r['expected_condition']} {r['clause_type']}".lower()
        hits = sum(1 for w in q_words if w in hay)
        if hits > 0:
            scored.append((hits, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    return {"rules": [r for _, r in scored[:10]]}


def _h_get_policy_rule(ctx: ToolContext, args: PolicyRuleIdInput) -> dict[str, Any]:
    r = ctx.db.scalar(
        select(PolicyRule).where(
            PolicyRule.id == args.policy_rule_id,
            PolicyRule.organization_id == ctx.organization_id,
        )
    )
    if not r:
        raise NotFoundError("Policy rule not found.")
    return {
        "id": r.id,
        "rule_name": r.rule_name,
        "expected_condition": r.expected_condition,
        "severity": r.severity,
        "preferred_wording": r.preferred_wording,
        "status": r.status,
    }


def _h_compare_clause_with_policy(ctx: ToolContext, args: CompareClausePolicyInput) -> dict[str, Any]:
    rule = _h_get_policy_rule(ctx, PolicyRuleIdInput(policy_rule_id=args.policy_rule_id))
    words = [w for w in rule["expected_condition"].lower().split() if len(w) > 4]
    low = args.clause_text.lower()
    matched = [w for w in words if w in low]
    ratio = len(matched) / len(words) if words else 0.0
    return {
        "rule_id": rule["id"],
        "rule_name": rule["rule_name"],
        "alignment_ratio": round(ratio, 2),
        "needs_review": ratio < 0.5,
    }


def _h_search_similar_approved_clauses(ctx: ToolContext, args: PolicySearchInput) -> dict[str, Any]:
    rules = _h_search_policy_knowledge(ctx, args)["rules"]
    return {
        "approved_clauses": [
            {"rule_name": r["rule_name"], "preferred_wording": r["preferred_wording"]}
            for r in rules
            if r.get("preferred_wording")
        ]
    }


def _h_classify_contract_type(ctx: ToolContext, args: ContractIdInput) -> dict[str, Any]:
    c = _get_contract(ctx, args.contract_id)
    text_resp = _h_extract_document_text(ctx, args)
    ctype, conf, evidence = classify_contract_deterministic(text_resp["text"], c.original_filename or c.title)
    return {"contract_type": ctype, "confidence": conf, "evidence": evidence}


def _h_extract_structured_clauses(ctx: ToolContext, args: ContractIdInput) -> dict[str, Any]:
    _get_contract(ctx, args.contract_id)
    clauses = list(
        ctx.db.scalars(
            select(ClauseRecord)
            .where(
                ClauseRecord.contract_id == args.contract_id,
                ClauseRecord.organization_id == ctx.organization_id,
            )
            .order_by(ClauseRecord.page_number, ClauseRecord.created_at)
        )
    )
    return {
        "clauses": [
            {
                "id": cl.id,
                "clause_type": cl.clause_type,
                "section_title": cl.section_title,
                "clause_text": cl.clause_text,
                "page_number": cl.page_number,
                "confidence": cl.confidence,
                "is_ambiguous": cl.is_ambiguous,
            }
            for cl in clauses
        ]
    }


def _h_calculate_contract_risk_summary(ctx: ToolContext, args: ContractIdInput) -> dict[str, Any]:
    _get_contract(ctx, args.contract_id)
    findings = list(
        ctx.db.scalars(
            select(ReviewFinding).where(
                ReviewFinding.contract_id == args.contract_id,
                ReviewFinding.organization_id == ctx.organization_id,
                ReviewFinding.verification_status != "rejected",
            )
        )
    )
    counts = {"critical": 0, "high": 0, "medium": 0, "low": 0, "informational": 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    overall = "low"
    if counts["critical"] > 0:
        overall = "critical"
    elif counts["high"] > 0:
        overall = "high"
    elif counts["medium"] > 0:
        overall = "medium"
    return {"overall_risk": overall, "counts": counts, "total_findings": len(findings)}


def _h_verify_evidence_quote(ctx: ToolContext, args: VerifyEvidenceInput) -> dict[str, Any]:
    _get_contract(ctx, args.contract_id)
    quote = " ".join((args.evidence_quote or "").split()).lower()
    if len(quote) < 12:
        return {"verified": False, "reason": "Evidence quote too short to verify."}
    clauses = list(
        ctx.db.scalars(
            select(ClauseRecord).where(
                ClauseRecord.contract_id == args.contract_id,
                ClauseRecord.organization_id == ctx.organization_id,
            )
        )
    )
    for cl in clauses:
        hay = " ".join((cl.clause_text or "").split()).lower()
        if quote in hay:
            page_ok = args.page_number is None or args.page_number == cl.page_number
            return {
                "verified": True,
                "page_match": page_ok,
                "actual_page": cl.page_number,
                "clause_id": cl.id,
            }
    return {"verified": False, "reason": "Quoted text was not found verbatim in stored contract clauses."}


def _h_calculate_notice_deadline(ctx: ToolContext, args: DeadlineCalcInput) -> dict[str, Any]:
    exp = date.fromisoformat(args.expiry_date)
    return calc_deadline_fn(exp, args.notice_days, args.reminder_lead_days)


def _h_create_proposed_obligation(ctx: ToolContext, args: ProposedObligationInput) -> dict[str, Any]:
    _get_contract(ctx, args.contract_id)
    ob = Obligation(
        organization_id=ctx.organization_id,
        contract_id=args.contract_id,
        title=args.title,
        description=args.description,
        category=args.category,
        responsible_party=args.responsible_party,
        due_date=date.fromisoformat(args.due_date) if args.due_date else None,
        reminder_date=date.fromisoformat(args.reminder_date) if args.reminder_date else None,
        priority=args.priority,
        status="needs_verification",
        source_clause=args.source_clause,
        source_page=args.source_page,
        verification_status=args.verification_status,
    )
    ctx.db.add(ob)
    ctx.db.commit()
    ctx.db.refresh(ob)
    return {"obligation_id": ob.id, "status": ob.status}


def _h_list_upcoming_obligations(ctx: ToolContext, _args: EmptyInput) -> dict[str, Any]:
    obs = list(
        ctx.db.scalars(
            select(Obligation).where(
                Obligation.organization_id == ctx.organization_id,
                Obligation.status.in_(["upcoming", "due_soon", "needs_verification"]),
            )
        )
    )
    return {
        "obligations": [
            {"id": o.id, "title": o.title, "due_date": o.due_date.isoformat() if o.due_date else None, "status": o.status}
            for o in obs
        ]
    }


def _h_get_overdue_obligations(ctx: ToolContext, _args: EmptyInput) -> dict[str, Any]:
    obs = list(
        ctx.db.scalars(
            select(Obligation).where(
                Obligation.organization_id == ctx.organization_id,
                Obligation.status == "overdue",
            )
        )
    )
    return {
        "obligations": [
            {"id": o.id, "title": o.title, "due_date": o.due_date.isoformat() if o.due_date else None}
            for o in obs
        ]
    }


def _h_mark_obligation_completed(ctx: ToolContext, args: CompleteObligationInput) -> dict[str, Any]:
    ob = ctx.db.scalar(
        select(Obligation).where(
            Obligation.id == args.obligation_id,
            Obligation.organization_id == ctx.organization_id,
        )
    )
    if not ob:
        raise NotFoundError("Obligation not found.")
    ob.status = "completed"
    record_audit_event(
        ctx.db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action="obligation.completed",
        resource_type="obligation",
        resource_id=ob.id,
    )
    ctx.db.commit()
    return {"obligation_id": ob.id, "status": ob.status}


def _h_create_redline_draft(ctx: ToolContext, args: RedlineInput) -> dict[str, Any]:
    c = _get_contract(ctx, args.contract_id)
    docx_bytes = build_redline_docx(c.title, args.proposals)
    return {"contract_id": c.id, "bytes_length": len(docx_bytes), "format": "docx", "status": "draft"}


def _h_draft_vendor_email(ctx: ToolContext, args: DraftEmailInput) -> dict[str, Any]:
    _get_contract(ctx, args.contract_id)
    draft = EmailDraft(
        organization_id=ctx.organization_id,
        contract_id=args.contract_id,
        workflow_id=ctx.workflow_id,
        subject=args.subject[:300],
        body=args.body,
        recipients_json=args.recipients,
        supporting_findings_json=args.supporting_findings,
        status="draft",
        created_by=ctx.user_id,
    )
    ctx.db.add(draft)
    ctx.db.commit()
    ctx.db.refresh(draft)
    return {"email_draft_id": draft.id, "status": draft.status}


def _h_request_human_approval(ctx: ToolContext, args: ApprovalRequestInput) -> dict[str, Any]:
    req = ApprovalRequest(
        organization_id=ctx.organization_id,
        workflow_id=args.workflow_id,
        action_type=args.action_type,
        requested_by=ctx.user_id,
        payload_json=args.payload,
        approval_status="pending",
    )
    ctx.db.add(req)
    ctx.db.commit()
    ctx.db.refresh(req)
    return {"approval_id": req.id, "approval_status": req.approval_status}


def _h_get_approval_status(ctx: ToolContext, args: ApprovalIdInput) -> dict[str, Any]:
    req = ctx.db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.id == args.approval_id,
            ApprovalRequest.organization_id == ctx.organization_id,
        )
    )
    if not req:
        raise NotFoundError("Approval request not found.")
    return {
        "approval_id": req.id,
        "approval_status": req.approval_status,
        "reviewer_comment": req.reviewer_comment,
    }


def _h_cancel_workflow(ctx: ToolContext, args: WorkflowIdInput) -> dict[str, Any]:
    wf = ctx.db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.id == args.workflow_id,
            WorkflowRun.organization_id == ctx.organization_id,
        )
    )
    if not wf:
        raise NotFoundError("Workflow not found.")
    wf.status = "cancelled"
    wf.completed_at = datetime.now(timezone.utc)
    ctx.db.commit()
    return {"workflow_id": wf.id, "status": wf.status}


def _h_record_tool_execution(ctx: ToolContext, args: ToolExecutionRecordInput) -> dict[str, Any]:
    ev = record_workflow_event(
        ctx.db,
        organization_id=ctx.organization_id,
        workflow_id=args.workflow_id,
        event_type="tool_called",
        node_name=args.tool_name,
        payload={"status": args.status, **args.summary},
    )
    return {"event_id": ev.id}


def _h_get_workflow_history(ctx: ToolContext, args: WorkflowIdInput) -> dict[str, Any]:
    events = list(
        ctx.db.scalars(
            select(WorkflowEvent)
            .where(
                WorkflowEvent.workflow_id == args.workflow_id,
                WorkflowEvent.organization_id == ctx.organization_id,
            )
            .order_by(WorkflowEvent.created_at)
        )
    )
    return {
        "events": [
            {"event_type": e.event_type, "node_name": e.node_name, "payload": e.event_payload}
            for e in events
        ]
    }


def _h_get_audit_events(ctx: ToolContext, args: AuditQueryInput) -> dict[str, Any]:
    logs = list(
        ctx.db.scalars(
            select(AuditLog)
            .where(AuditLog.organization_id == ctx.organization_id)
            .order_by(AuditLog.created_at.desc())
            .limit(args.limit)
        )
    )
    return {
        "events": [
            {"action": entry.action, "resource_type": entry.resource_type, "resource_id": entry.resource_id}
            for entry in logs
        ]
    }


def build_default_tool_registry() -> ToolRegistry:
    reg = ToolRegistry()
    tools = [
        # Document tools
        RegisteredTool("get_contract_metadata", "document", "Retrieve structured contract metadata.", ContractIdInput, None, _h_get_contract_metadata),
        RegisteredTool("extract_document_text", "document", "Retrieve page-indexed text of a contract.", ContractIdInput, None, _h_extract_document_text),
        RegisteredTool("search_contract_clauses", "document", "Hybrid search across contract chunks.", SearchContractInput, None, _h_search_contract_clauses),
        RegisteredTool("get_clause_by_id", "document", "Fetch a single clause record by ID.", ClauseIdInput, None, _h_get_clause_by_id),
        RegisteredTool("get_document_page", "document", "Fetch extracted text for a specific page.", PageLookupInput, None, _h_get_document_page),
        RegisteredTool("compare_contract_versions", "document", "Compare clauses of two contracts deterministically.", CompareVersionsInput, None, _h_compare_contract_versions),
        # Policy & RAG tools
        RegisteredTool("get_company_playbook", "policy", "Retrieve approved company playbook rules.", PlaybookLookupInput, None, _h_get_company_playbook),
        RegisteredTool("search_policy_knowledge", "policy", "Search approved organization policy rules.", PolicySearchInput, None, _h_search_policy_knowledge),
        RegisteredTool("get_policy_rule", "policy", "Fetch a single policy rule by ID.", PolicyRuleIdInput, None, _h_get_policy_rule),
        RegisteredTool("compare_clause_with_policy", "policy", "Evaluate clause overlap against a policy rule.", CompareClausePolicyInput, None, _h_compare_clause_with_policy),
        RegisteredTool("search_similar_approved_clauses", "policy", "Find approved fallback wording in playbook.", PolicySearchInput, None, _h_search_similar_approved_clauses),
        # Analysis tools
        RegisteredTool("classify_contract_type", "analysis", "Classify a contract type with confidence.", ContractIdInput, None, _h_classify_contract_type),
        RegisteredTool("extract_structured_clauses", "analysis", "Retrieve extracted structured clauses.", ContractIdInput, None, _h_extract_structured_clauses),
        RegisteredTool("calculate_contract_risk_summary", "analysis", "Aggregate verified risk findings summary.", ContractIdInput, None, _h_calculate_contract_risk_summary),
        RegisteredTool("verify_evidence_quote", "analysis", "Verify quoted evidence exists verbatim on cited page.", VerifyEvidenceInput, None, _h_verify_evidence_quote),
        # Obligation tools
        RegisteredTool("calculate_notice_deadline", "obligation", "Compute notice and reminder dates deterministically.", DeadlineCalcInput, None, _h_calculate_notice_deadline),
        RegisteredTool("create_proposed_obligation", "obligation", "Create a proposed obligation record.", ProposedObligationInput, EDITOR_ROLES, _h_create_proposed_obligation, idempotent=False),
        RegisteredTool("list_upcoming_obligations", "obligation", "List upcoming and due-soon obligations.", EmptyInput, None, _h_list_upcoming_obligations),
        RegisteredTool("get_overdue_obligations", "obligation", "List overdue obligations.", EmptyInput, None, _h_get_overdue_obligations),
        RegisteredTool("mark_obligation_completed", "obligation", "Mark an obligation as completed.", CompleteObligationInput, EDITOR_ROLES, _h_mark_obligation_completed),
        # Negotiation tools
        RegisteredTool("create_redline_draft", "negotiation", "Generate draft redline DOCX bytes.", RedlineInput, EDITOR_ROLES, _h_create_redline_draft),
        RegisteredTool("draft_vendor_email", "negotiation", "Save a draft vendor email (never auto-sends).", DraftEmailInput, EDITOR_ROLES, _h_draft_vendor_email, idempotent=False),
        # Approval & workflow tools
        RegisteredTool("request_human_approval", "workflow", "Create a pending human approval request.", ApprovalRequestInput, None, _h_request_human_approval, idempotent=False),
        RegisteredTool("get_approval_status", "workflow", "Check approval status.", ApprovalIdInput, None, _h_get_approval_status),
        RegisteredTool("cancel_workflow", "workflow", "Cancel an active workflow run.", WorkflowIdInput, APPROVER_ROLES, _h_cancel_workflow),
        # Audit tools
        RegisteredTool("record_tool_execution", "audit", "Record tool execution in workflow events.", ToolExecutionRecordInput, None, _h_record_tool_execution, idempotent=False),
        RegisteredTool("get_workflow_history", "audit", "Retrieve workflow execution event log.", WorkflowIdInput, None, _h_get_workflow_history),
        RegisteredTool("get_audit_events", "audit", "Retrieve organization audit log entries.", AuditQueryInput, None, _h_get_audit_events),
    ]
    for t in tools:
        reg.register(t)
    return reg


tool_registry = build_default_tool_registry()
