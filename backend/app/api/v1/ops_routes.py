from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.checkpointer.factory import checkpointer_mode
from app.agents.graphs.runner import start_workflow
from app.agents.prompts.templates import EMAIL_DRAFT_SYSTEM, build_email_prompt
from app.agents.runtime import parse_json_safely
from app.auth.dependencies import AuthContext, get_current_user, require_approver, require_editor
from app.config.settings import get_settings
from app.core.exceptions import NotFoundError, UnauthorizedError
from app.db.session import get_db
from app.models.entities import (
    ApprovalRequest,
    AuditLog,
    Contract,
    EmailDraft,
    ModelUsageLog,
    Obligation,
    PolicyPlaybook,
    PolicyRule,
    ReviewFinding,
    WorkflowRun,
)
from app.repositories.audit import record_audit_event
from app.schemas import (
    EmailDraftRequest,
    ObligationCreateRequest,
    ObligationUpdateRequest,
    PlaybookCreateRequest,
    PlaybookUpdateRequest,
    PolicyRuleCreateRequest,
    PolicyRuleUpdateRequest,
)
from app.services.llm.base import LLMProviderError, LLMRequest
from app.services.llm.router import get_llm_router
from app.services.obligations.monitor import refresh_obligation_statuses
from app.services.storage.service import get_storage_service

obligations_router = APIRouter(prefix="/obligations", tags=["obligations"])
playbooks_router = APIRouter(prefix="/playbooks", tags=["playbooks"])
policies_router = APIRouter(prefix="/policies", tags=["policies"])
emails_router = APIRouter(prefix="/emails", tags=["emails"])
audit_router = APIRouter(prefix="/audit", tags=["audit"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])


# ── Obligations ────────────────────────────────────────────────────────────

def _ser_ob(o: Obligation) -> dict:
    return {
        "id": o.id,
        "contract_id": o.contract_id,
        "clause_id": o.clause_id,
        "title": o.title,
        "description": o.description,
        "category": o.category,
        "responsible_party": o.responsible_party,
        "responsible_user_id": o.responsible_user_id,
        "due_date": o.due_date.isoformat() if o.due_date else None,
        "reminder_date": o.reminder_date.isoformat() if o.reminder_date else None,
        "recurrence": o.recurrence,
        "priority": o.priority,
        "status": o.status,
        "source_clause": o.source_clause,
        "source_page": o.source_page,
        "verification_status": o.verification_status,
        "created_at": o.created_at.isoformat() if o.created_at else None,
    }


@obligations_router.post("/", status_code=201)
def create_obligation(
    payload: ObligationCreateRequest,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    c = db.scalar(
        select(Contract).where(Contract.id == payload.contract_id, Contract.organization_id == ctx.organization_id)
    )
    if not c:
        raise NotFoundError("Contract not found.")
    ob = Obligation(
        organization_id=ctx.organization_id,
        contract_id=c.id,
        title=payload.title,
        description=payload.description,
        category=payload.category,
        responsible_party=payload.responsible_party,
        due_date=date.fromisoformat(payload.due_date) if payload.due_date else None,
        reminder_date=date.fromisoformat(payload.reminder_date) if payload.reminder_date else None,
        recurrence=payload.recurrence,
        priority=payload.priority,
        status="needs_verification" if not payload.due_date else "upcoming",
        source_clause=payload.source_clause,
        source_page=payload.source_page,
        verification_status="verified" if payload.source_clause else "needs_verification",
    )
    db.add(ob)
    record_audit_event(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action="obligation.created",
        resource_type="obligation",
        resource_id=ob.id,
    )
    db.commit()
    db.refresh(ob)
    return _ser_ob(ob)


@obligations_router.post("/extract/{contract_id}", status_code=202)
def extract_obligations_workflow(
    contract_id: str,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    c = db.scalar(
        select(Contract).where(Contract.id == contract_id, Contract.organization_id == ctx.organization_id)
    )
    if not c:
        raise NotFoundError("Contract not found.")
    wf = start_workflow(
        db,
        workflow_type="obligation_monitoring",
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        role=ctx.role,
        contract_id=c.id,
        prevent_duplicate=False,
    )
    return {"workflow_id": wf.id, "status": wf.status}


@obligations_router.post("/check-due")
def check_due_obligations(
    x_scheduler_token: str | None = Header(default=None, alias="X-Scheduler-Token"),
    db: Session = Depends(get_db),
):
    """
    Protected endpoint for optional GitHub Actions scheduled checks.
    Never requires a continuously running background worker on free hosting.
    """
    settings = get_settings()
    if not settings.scheduler_secret_token or x_scheduler_token != settings.scheduler_secret_token:
        raise UnauthorizedError("Invalid or missing scheduler token.")
    return refresh_obligation_statuses(db)


@obligations_router.get("/")
def list_obligations(
    status: str | None = Query(default=None),
    contract_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Sweep statuses deterministically on dashboard/list load
    refresh_obligation_statuses(db, organization_id=ctx.organization_id)
    stmt = select(Obligation).where(Obligation.organization_id == ctx.organization_id)
    if status:
        stmt = stmt.where(Obligation.status == status)
    if contract_id:
        stmt = stmt.where(Obligation.contract_id == contract_id)
    rows = list(db.scalars(stmt.order_by(Obligation.due_date.asc().nulls_last())))
    return {"items": [_ser_ob(o) for o in rows]}


@obligations_router.get("/{obligation_id}")
def get_obligation(
    obligation_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ob = db.scalar(
        select(Obligation).where(Obligation.id == obligation_id, Obligation.organization_id == ctx.organization_id)
    )
    if not ob:
        raise NotFoundError("Obligation not found.")
    return _ser_ob(ob)


@obligations_router.patch("/{obligation_id}")
def update_obligation(
    obligation_id: str,
    payload: ObligationUpdateRequest,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    ob = db.scalar(
        select(Obligation).where(Obligation.id == obligation_id, Obligation.organization_id == ctx.organization_id)
    )
    if not ob:
        raise NotFoundError("Obligation not found.")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        if k in {"due_date", "reminder_date"} and v is not None:
            setattr(ob, k, date.fromisoformat(v))
        else:
            setattr(ob, k, v)
    record_audit_event(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action="obligation.updated",
        resource_type="obligation",
        resource_id=ob.id,
        metadata={"fields": list(data.keys())},
    )
    db.commit()
    db.refresh(ob)
    return _ser_ob(ob)


@obligations_router.post("/{obligation_id}/complete")
def complete_obligation(
    obligation_id: str,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    ob = db.scalar(
        select(Obligation).where(Obligation.id == obligation_id, Obligation.organization_id == ctx.organization_id)
    )
    if not ob:
        raise NotFoundError("Obligation not found.")
    ob.status = "completed"
    record_audit_event(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action="obligation.completed",
        resource_type="obligation",
        resource_id=ob.id,
    )
    db.commit()
    db.refresh(ob)
    return _ser_ob(ob)


# ── Playbooks & Policies ───────────────────────────────────────────────────

def _ser_rule(r: PolicyRule) -> dict:
    return {
        "id": r.id,
        "playbook_id": r.playbook_id,
        "rule_name": r.rule_name,
        "rule_description": r.rule_description,
        "expected_condition": r.expected_condition,
        "clause_type": r.clause_type,
        "severity": r.severity,
        "preferred_wording": r.preferred_wording,
        "status": r.status,
        "version": r.version,
        "created_by": r.created_by,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def _ser_playbook(pb: PolicyPlaybook, rules: list[PolicyRule]) -> dict:
    return {
        "id": pb.id,
        "title": pb.title,
        "description": pb.description,
        "contract_type": pb.contract_type,
        "version": pb.version,
        "status": pb.status,
        "created_by": pb.created_by,
        "created_at": pb.created_at.isoformat() if pb.created_at else None,
        "rules": [_ser_rule(r) for r in rules],
    }


@playbooks_router.post("/", status_code=201)
def create_playbook(
    payload: PlaybookCreateRequest,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    pb = PolicyPlaybook(
        organization_id=ctx.organization_id,
        title=payload.title,
        description=payload.description,
        contract_type=payload.contract_type,
        status="draft" if payload.status == "approved" and ctx.role not in {"owner", "admin", "legal_reviewer"} else payload.status,
        created_by=ctx.user_id,
    )
    db.add(pb)
    db.flush()
    record_audit_event(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action="playbook.created",
        resource_type="playbook",
        resource_id=pb.id,
    )
    db.commit()
    db.refresh(pb)
    return _ser_playbook(pb, [])


@playbooks_router.get("/")
def list_playbooks(
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pbs = list(
        db.scalars(
            select(PolicyPlaybook)
            .where(PolicyPlaybook.organization_id == ctx.organization_id)
            .order_by(PolicyPlaybook.created_at.desc())
        )
    )
    items = []
    for pb in pbs:
        rules = list(
            db.scalars(
                select(PolicyRule).where(
                    PolicyRule.playbook_id == pb.id,
                    PolicyRule.organization_id == ctx.organization_id,
                )
            )
        )
        items.append(_ser_playbook(pb, rules))
    return {"items": items}


@playbooks_router.patch("/{playbook_id}")
def update_playbook(
    playbook_id: str,
    payload: PlaybookUpdateRequest,
    ctx: AuthContext = Depends(require_approver),
    db: Session = Depends(get_db),
):
    pb = db.scalar(
        select(PolicyPlaybook).where(
            PolicyPlaybook.id == playbook_id,
            PolicyPlaybook.organization_id == ctx.organization_id,
        )
    )
    if not pb:
        raise NotFoundError("Playbook not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(pb, k, v)
    pb.version += 1
    db.commit()
    db.refresh(pb)
    rules = list(db.scalars(select(PolicyRule).where(PolicyRule.playbook_id == pb.id)))
    return _ser_playbook(pb, rules)


@playbooks_router.delete("/{playbook_id}")
def delete_playbook(
    playbook_id: str,
    ctx: AuthContext = Depends(require_approver),
    db: Session = Depends(get_db),
):
    pb = db.scalar(
        select(PolicyPlaybook).where(
            PolicyPlaybook.id == playbook_id,
            PolicyPlaybook.organization_id == ctx.organization_id,
        )
    )
    if not pb:
        raise NotFoundError("Playbook not found.")
    db.delete(pb)
    db.commit()
    return {"deleted": True}


@policies_router.post("/", status_code=201)
def create_policy_rule(
    payload: PolicyRuleCreateRequest,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    pb = db.scalar(
        select(PolicyPlaybook).where(
            PolicyPlaybook.id == payload.playbook_id,
            PolicyPlaybook.organization_id == ctx.organization_id,
        )
    )
    if not pb:
        raise NotFoundError("Playbook not found.")
    rule = PolicyRule(
        organization_id=ctx.organization_id,
        playbook_id=pb.id,
        rule_name=payload.rule_name,
        rule_description=payload.rule_description,
        expected_condition=payload.expected_condition,
        clause_type=payload.clause_type,
        severity=payload.severity,
        preferred_wording=payload.preferred_wording,
        status="draft" if ctx.role not in {"owner", "admin", "legal_reviewer"} else payload.status,
        created_by=ctx.user_id,
    )
    db.add(rule)
    db.flush()
    record_audit_event(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action="policy_rule.created",
        resource_type="policy_rule",
        resource_id=rule.id,
    )
    db.commit()
    db.refresh(rule)
    return _ser_rule(rule)


@policies_router.get("/")
def list_policies(
    search: str | None = Query(default=None),
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(PolicyRule).where(PolicyRule.organization_id == ctx.organization_id)
    if search:
        stmt = stmt.where(PolicyRule.rule_name.ilike(f"%{search}%"))
    rows = list(db.scalars(stmt.order_by(PolicyRule.created_at.desc())))
    return {"items": [_ser_rule(r) for r in rows]}


@policies_router.patch("/{policy_id}")
def update_policy_rule(
    policy_id: str,
    payload: PolicyRuleUpdateRequest,
    ctx: AuthContext = Depends(require_approver),
    db: Session = Depends(get_db),
):
    rule = db.scalar(
        select(PolicyRule).where(
            PolicyRule.id == policy_id,
            PolicyRule.organization_id == ctx.organization_id,
        )
    )
    if not rule:
        raise NotFoundError("Policy rule not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(rule, k, v)
    rule.version += 1
    record_audit_event(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action="policy_rule.updated",
        resource_type="policy_rule",
        resource_id=rule.id,
    )
    db.commit()
    db.refresh(rule)
    return _ser_rule(rule)


# ── Email Assistant (Draft Only — Never Auto-Sends) ────────────────────────

@emails_router.post("/draft", status_code=201)
def draft_email(
    payload: EmailDraftRequest,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    c = db.scalar(
        select(Contract).where(Contract.id == payload.contract_id, Contract.organization_id == ctx.organization_id)
    )
    if not c:
        raise NotFoundError("Contract not found.")
    findings = list(
        db.scalars(
            select(ReviewFinding).where(
                ReviewFinding.contract_id == c.id,
                ReviewFinding.organization_id == ctx.organization_id,
                ReviewFinding.verification_status != "rejected",
            )
        )
    )
    f_dicts = [
        {
            "category": f.category,
            "severity": f.severity,
            "description": f.description,
            "page_number": f.page_number,
            "suggested_action": f.suggested_action,
        }
        for f in findings
    ]
    subject = f"Review Comments — {c.title}"
    body = ""
    router = get_llm_router()
    if router.primary.is_configured() and f_dicts:
        try:
            resp = router.generate(
                LLMRequest(
                    system_prompt=EMAIL_DRAFT_SYSTEM,
                    user_prompt=build_email_prompt(c.title, c.counterparty or "", f_dicts, payload.tone),
                    temperature=0.2,
                    json_mode=True,
                ),
                db=db,
                organization_id=ctx.organization_id,
            )
            if not resp.is_mock:
                parsed = parse_json_safely(resp.content)
                if isinstance(parsed, dict):
                    subject = str(parsed.get("subject", subject))
                    body = str(parsed.get("body", ""))
        except (LLMProviderError, ValueError, TypeError):
            pass

    if not body:
        bullets = "\n".join(
            f"- {f['category'].replace('_', ' ').title()} (Page {f['page_number'] or 'N/A'}, {f['severity'].upper()}): "
            f"{f['suggested_action'] or f['description']}"
            for f in f_dicts[:8]
        ) or "- We are reviewing the agreement terms and will follow up with specific comments."
        body = (
            f"Hello {c.counterparty or 'Team'},\n\n"
            f"Thank you for providing {c.title}. Following our review, we would like to discuss "
            f"the following points before finalizing execution:\n\n{bullets}\n\n"
            f"{payload.instructions + chr(10) + chr(10) if payload.instructions else ''}"
            "Please share your availability for a brief call to align on updated wording.\n\n"
            "Best regards,\n[Your Name / Legal Operations]\n\n"
            "[DRAFT — Requires human approval before sending]"
        )

    draft = EmailDraft(
        organization_id=ctx.organization_id,
        contract_id=c.id,
        subject=subject[:300],
        body=body,
        recipients_json=payload.recipients or ["[counterparty-contact@example.com]"],
        supporting_findings_json=f_dicts[:10],
        status="draft",
        created_by=ctx.user_id,
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return {
        "id": draft.id,
        "contract_id": draft.contract_id,
        "subject": draft.subject,
        "body": draft.body,
        "recipients": draft.recipients_json,
        "supporting_findings": draft.supporting_findings_json,
        "status": draft.status,
        "note": "Draft saved only. LegalMind never sends external emails automatically.",
    }


@emails_router.get("/")
def list_email_drafts(
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list(
        db.scalars(
            select(EmailDraft)
            .where(EmailDraft.organization_id == ctx.organization_id)
            .order_by(EmailDraft.created_at.desc())
        )
    )
    return {
        "items": [
            {
                "id": d.id,
                "contract_id": d.contract_id,
                "subject": d.subject,
                "body": d.body,
                "recipients": d.recipients_json,
                "status": d.status,
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in rows
        ]
    }


# ── Audit & Admin ──────────────────────────────────────────────────────────

@audit_router.get("/")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logs = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.organization_id == ctx.organization_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    )
    return {
        "items": [
            {
                "id": entry.id,
                "user_id": entry.user_id,
                "action": entry.action,
                "resource_type": entry.resource_type,
                "resource_id": entry.resource_id,
                "metadata_json": entry.metadata_json,
                "created_at": entry.created_at.isoformat() if entry.created_at else None,
            }
            for entry in logs
        ]
    }


@admin_router.get("/usage")
def get_model_usage(
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logs = list(
        db.scalars(
            select(ModelUsageLog)
            .where(ModelUsageLog.organization_id == ctx.organization_id)
            .order_by(ModelUsageLog.created_at.desc())
            .limit(100)
        )
    )
    return {
        "total_requests": len(logs),
        "total_input_tokens": sum(entry.input_tokens for entry in logs),
        "total_output_tokens": sum(entry.output_tokens for entry in logs),
        "items": [
            {
                "id": entry.id,
                "provider": entry.provider,
                "model_name": entry.model_name,
                "input_tokens": entry.input_tokens,
                "output_tokens": entry.output_tokens,
                "request_status": entry.request_status,
                "latency_ms": entry.latency_ms,
                "created_at": entry.created_at.isoformat() if entry.created_at else None,
            }
            for entry in logs
        ],
    }


@admin_router.get("/system-health")
def get_system_health(ctx: AuthContext = Depends(get_current_user)):
    settings = get_settings()
    try:
        storage_mode = get_storage_service().mode
    except Exception:
        storage_mode = "unconfigured"
    return {
        "app_env": settings.app_env,
        "database_dialect": "postgresql" if settings.is_postgres else "sqlite",
        "storage_mode": storage_mode,
        "checkpointer_mode": checkpointer_mode(),
        "llm": get_llm_router().health(),
        "embedding": {
            "provider": settings.embedding_provider,
            "model": settings.resolved_embedding_model,
            "dimensions": settings.embedding_dimensions,
        },
        "privacy_notice": settings.privacy_notice(),
    }


@admin_router.get("/dashboard-summary")
def get_dashboard_summary(
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    refresh_obligation_statuses(db, organization_id=ctx.organization_id)
    org_id = ctx.organization_id
    total_contracts = db.scalar(select(func.count(Contract.id)).where(Contract.organization_id == org_id)) or 0
    awaiting_review = db.scalar(
        select(func.count(Contract.id)).where(
            Contract.organization_id == org_id,
            Contract.status.in_(["uploaded", "parsed", "waiting_approval"]),
        )
    ) or 0
    high_risk = db.scalar(
        select(func.count(Contract.id)).where(
            Contract.organization_id == org_id,
            Contract.risk_level.in_(["critical", "high"]),
        )
    ) or 0
    pending_approvals = db.scalar(
        select(func.count(ApprovalRequest.id)).where(
            ApprovalRequest.organization_id == org_id,
            ApprovalRequest.approval_status == "pending",
        )
    ) or 0
    upcoming_obs = db.scalar(
        select(func.count(Obligation.id)).where(
            Obligation.organization_id == org_id,
            Obligation.status.in_(["upcoming", "due_soon", "needs_verification"]),
        )
    ) or 0
    overdue_obs = db.scalar(
        select(func.count(Obligation.id)).where(
            Obligation.organization_id == org_id,
            Obligation.status == "overdue",
        )
    ) or 0
    renewals = db.scalar(
        select(func.count(Contract.id)).where(
            Contract.organization_id == org_id,
            Contract.renewal_date.is_not(None),
        )
    ) or 0
    recent_wfs = list(
        db.scalars(
            select(WorkflowRun)
            .where(WorkflowRun.organization_id == org_id)
            .order_by(WorkflowRun.started_at.desc())
            .limit(8)
        )
    )
    risk_rows = db.execute(
        select(ReviewFinding.severity, func.count(ReviewFinding.id))
        .where(
            ReviewFinding.organization_id == org_id,
            ReviewFinding.verification_status != "rejected",
        )
        .group_by(ReviewFinding.severity)
    ).all()
    risk_dist = {k: v for k, v in risk_rows}

    return {
        "kpis": {
            "total_contracts": total_contracts,
            "awaiting_review": awaiting_review,
            "high_risk_contracts": high_risk,
            "pending_approvals": pending_approvals,
            "upcoming_renewals": renewals,
            "upcoming_obligations": upcoming_obs,
            "overdue_obligations": overdue_obs,
        },
        "risk_distribution": {
            "critical": risk_dist.get("critical", 0),
            "high": risk_dist.get("high", 0),
            "medium": risk_dist.get("medium", 0),
            "low": risk_dist.get("low", 0),
            "informational": risk_dist.get("informational", 0),
        },
        "recent_workflows": [
            {
                "id": w.id,
                "contract_id": w.contract_id,
                "workflow_type": w.workflow_type,
                "status": w.status,
                "current_step": w.current_step,
                "started_at": w.started_at.isoformat() if w.started_at else None,
            }
            for w in recent_wfs
        ],
    }
