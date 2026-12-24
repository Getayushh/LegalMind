from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graphs.runner import resume_workflow, start_workflow
from app.agents.tools.registry import tool_registry
from app.auth.dependencies import AuthContext, get_current_user, require_approver, require_editor
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models.entities import (
    ApprovalRequest,
    Contract,
    WorkflowEvent,
    WorkflowRun,
)
from app.repositories.audit import record_audit_event
from app.schemas import (
    AgentRunRequest,
    ApprovalActionRequest,
    ComparisonStartRequest,
    ReviewStartRequest,
    WorkflowDecisionRequest,
)
from app.services.negotiation.redline import build_redline_docx

reviews_router = APIRouter(prefix="/reviews", tags=["reviews"])
negotiations_router = APIRouter(prefix="/negotiations", tags=["negotiations"])
comparisons_router = APIRouter(prefix="/comparisons", tags=["comparisons"])
approvals_router = APIRouter(prefix="/approvals", tags=["approvals"])
agent_router = APIRouter(prefix="/agent", tags=["agent"])


def _serialize_workflow(wf: WorkflowRun) -> dict:
    return {
        "id": wf.id,
        "organization_id": wf.organization_id,
        "contract_id": wf.contract_id,
        "workflow_type": wf.workflow_type,
        "status": wf.status,
        "current_step": wf.current_step,
        "thread_id": wf.thread_id,
        "initiated_by": wf.initiated_by,
        "input_json": wf.input_json,
        "output_json": wf.output_json,
        "error_message": wf.error_message,
        "started_at": wf.started_at.isoformat() if wf.started_at else None,
        "completed_at": wf.completed_at.isoformat() if wf.completed_at else None,
    }


def _get_wf(db: Session, workflow_id: str, org_id: str) -> WorkflowRun:
    wf = db.scalar(
        select(WorkflowRun).where(WorkflowRun.id == workflow_id, WorkflowRun.organization_id == org_id)
    )
    if not wf:
        raise NotFoundError("Workflow run not found.")
    return wf


# ── Reviews ────────────────────────────────────────────────────────────────

@reviews_router.post("/", status_code=202)
def start_contract_review(
    payload: ReviewStartRequest,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    contract = db.scalar(
        select(Contract).where(
            Contract.id == payload.contract_id,
            Contract.organization_id == ctx.organization_id,
        )
    )
    if not contract:
        raise NotFoundError("Contract not found.")

    wf = start_workflow(
        db,
        workflow_type="contract_review",
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        role=ctx.role,
        contract_id=contract.id,
        input_data={"scope": payload.scope},
        prevent_duplicate=payload.prevent_duplicate,
    )
    return {"workflow_id": wf.id, "status": wf.status, "workflow": _serialize_workflow(wf)}


@reviews_router.get("/{workflow_id}")
def get_review_status(
    workflow_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_workflow(_get_wf(db, workflow_id, ctx.organization_id))


@reviews_router.get("/{workflow_id}/report")
def get_review_report(
    workflow_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wf = _get_wf(db, workflow_id, ctx.organization_id)
    return {"workflow_id": wf.id, "status": wf.status, "report": wf.output_json}


@reviews_router.post("/{workflow_id}/resume")
def resume_review_workflow(
    workflow_id: str,
    payload: WorkflowDecisionRequest,
    ctx: AuthContext = Depends(require_approver),
    db: Session = Depends(get_db),
):
    wf = resume_workflow(
        db,
        workflow_id=workflow_id,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        role=ctx.role,
        decision=payload.decision,
        comment=payload.comment,
    )
    return _serialize_workflow(wf)


@reviews_router.post("/{workflow_id}/cancel")
def cancel_review_workflow(
    workflow_id: str,
    ctx: AuthContext = Depends(require_approver),
    db: Session = Depends(get_db),
):
    wf = _get_wf(db, workflow_id, ctx.organization_id)
    wf.status = "cancelled"
    wf.completed_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action="workflow.cancelled",
        resource_type="workflow",
        resource_id=wf.id,
    )
    db.commit()
    return _serialize_workflow(wf)


# ── Negotiations ───────────────────────────────────────────────────────────

@negotiations_router.post("/{contract_id}/generate", status_code=202)
def generate_negotiation(
    contract_id: str,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    contract = db.scalar(
        select(Contract).where(Contract.id == contract_id, Contract.organization_id == ctx.organization_id)
    )
    if not contract:
        raise NotFoundError("Contract not found.")
    wf = start_workflow(
        db,
        workflow_type="negotiation",
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        role=ctx.role,
        contract_id=contract.id,
        prevent_duplicate=False,
    )
    return {"workflow_id": wf.id, "status": wf.status, "workflow": _serialize_workflow(wf)}


@negotiations_router.get("/{workflow_id}")
def get_negotiation_workflow(
    workflow_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_workflow(_get_wf(db, workflow_id, ctx.organization_id))


@negotiations_router.get("/{contract_id}/redlines")
def list_contract_redlines(
    contract_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wfs = list(
        db.scalars(
            select(WorkflowRun)
            .where(
                WorkflowRun.organization_id == ctx.organization_id,
                WorkflowRun.contract_id == contract_id,
                WorkflowRun.workflow_type == "negotiation",
            )
            .order_by(WorkflowRun.started_at.desc())
        )
    )
    return {"items": [_serialize_workflow(w) for w in wfs]}


@negotiations_router.get("/{contract_id}/redline-docx")
def download_redline_docx(
    contract_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = db.scalar(
        select(Contract).where(Contract.id == contract_id, Contract.organization_id == ctx.organization_id)
    )
    if not c:
        raise NotFoundError("Contract not found.")
    latest = db.scalar(
        select(WorkflowRun)
        .where(
            WorkflowRun.organization_id == ctx.organization_id,
            WorkflowRun.contract_id == contract_id,
            WorkflowRun.workflow_type == "negotiation",
        )
        .order_by(WorkflowRun.started_at.desc())
    )
    proposals = (latest.output_json or {}).get("proposals", []) if latest else []
    docx_bytes = build_redline_docx(c.title, proposals)
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="redline-draft-{c.id[:8]}.docx"'},
    )


# ── Comparisons ────────────────────────────────────────────────────────────

@comparisons_router.post("/", status_code=202)
def start_comparison(
    payload: ComparisonStartRequest,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    wf = start_workflow(
        db,
        workflow_type="contract_comparison",
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        role=ctx.role,
        contract_id=payload.original_contract_id,
        input_data={
            "original_contract_id": payload.original_contract_id,
            "revised_contract_id": payload.revised_contract_id,
            "original_version_doc_id": payload.original_version_doc_id,
            "revised_version_doc_id": payload.revised_version_doc_id,
        },
        prevent_duplicate=False,
    )
    return {"workflow_id": wf.id, "status": wf.status, "workflow": _serialize_workflow(wf)}


@comparisons_router.get("/{workflow_id}")
def get_comparison_result(
    workflow_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_workflow(_get_wf(db, workflow_id, ctx.organization_id))


# ── Approvals ──────────────────────────────────────────────────────────────

def _serialize_approval(a: ApprovalRequest) -> dict:
    return {
        "id": a.id,
        "organization_id": a.organization_id,
        "workflow_id": a.workflow_id,
        "action_type": a.action_type,
        "requested_by": a.requested_by,
        "assigned_to": a.assigned_to,
        "payload_json": a.payload_json,
        "approval_status": a.approval_status,
        "reviewer_id": a.reviewer_id,
        "reviewer_comment": a.reviewer_comment,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "reviewed_at": a.reviewed_at.isoformat() if a.reviewed_at else None,
    }


@approvals_router.get("/")
def list_approvals(
    status: str | None = Query(default=None),
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(ApprovalRequest).where(ApprovalRequest.organization_id == ctx.organization_id)
    if status:
        stmt = stmt.where(ApprovalRequest.approval_status == status)
    rows = list(db.scalars(stmt.order_by(ApprovalRequest.created_at.desc())))
    return {"items": [_serialize_approval(r) for r in rows]}


@approvals_router.get("/{approval_id}")
def get_approval(
    approval_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    req = db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.organization_id == ctx.organization_id,
        )
    )
    if not req:
        raise NotFoundError("Approval request not found.")
    return _serialize_approval(req)


def _process_approval(
    db: Session,
    ctx: AuthContext,
    approval_id: str,
    decision: str,
    comment: str,
) -> dict:
    req = db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.organization_id == ctx.organization_id,
        )
    )
    if not req:
        raise NotFoundError("Approval request not found.")
    if req.approval_status != "pending":
        return {"approval": _serialize_approval(req), "resumed": False, "note": "Already decided."}

    req.approval_status = decision
    req.reviewer_id = ctx.user_id
    req.reviewer_comment = comment
    req.reviewed_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        action=f"approval.{decision}",
        resource_type="approval_request",
        resource_id=req.id,
        metadata={"workflow_id": req.workflow_id, "action_type": req.action_type},
    )
    db.commit()

    wf = resume_workflow(
        db,
        workflow_id=req.workflow_id,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        role=ctx.role,
        decision=decision,
        comment=comment,
    )
    if wf.status == "failed":
        req.approval_status = "pending"
        req.reviewer_id = None
        req.reviewed_at = None
        db.commit()
        db.refresh(req)
        return {
            "approval": _serialize_approval(req),
            "workflow": _serialize_workflow(wf),
            "resumed": False,
        }
    db.refresh(req)
    return {
        "approval": _serialize_approval(req),
        "workflow": _serialize_workflow(wf),
        "resumed": True,
    }


@approvals_router.post("/{approval_id}/approve")
def approve_request(
    approval_id: str,
    payload: ApprovalActionRequest,
    ctx: AuthContext = Depends(require_approver),
    db: Session = Depends(get_db),
):
    return _process_approval(db, ctx, approval_id, "approved", payload.comment)


@approvals_router.post("/{approval_id}/reject")
def reject_request(
    approval_id: str,
    payload: ApprovalActionRequest,
    ctx: AuthContext = Depends(require_approver),
    db: Session = Depends(get_db),
):
    return _process_approval(db, ctx, approval_id, "rejected", payload.comment)


# ── Agent Operations ───────────────────────────────────────────────────────

@agent_router.post("/run", status_code=202)
def run_agent_workflow(
    payload: AgentRunRequest,
    ctx: AuthContext = Depends(require_editor),
    db: Session = Depends(get_db),
):
    wf = start_workflow(
        db,
        workflow_type=payload.workflow_type,
        organization_id=ctx.organization_id,
        user_id=ctx.user_id,
        role=ctx.role,
        contract_id=payload.contract_id,
        input_data=payload.input_data,
        prevent_duplicate=False,
    )
    return _serialize_workflow(wf)


@agent_router.get("/tools")
def list_registered_tools(ctx: AuthContext = Depends(get_current_user)):
    return {"tools": tool_registry.list_tools()}


@agent_router.get("/workflows")
def list_workflows(
    contract_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(WorkflowRun).where(WorkflowRun.organization_id == ctx.organization_id)
    if contract_id:
        stmt = stmt.where(WorkflowRun.contract_id == contract_id)
    rows = list(db.scalars(stmt.order_by(WorkflowRun.started_at.desc()).limit(limit)))
    return {"items": [_serialize_workflow(w) for w in rows]}


@agent_router.get("/workflows/{workflow_id}")
def get_workflow_detail(
    workflow_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_workflow(_get_wf(db, workflow_id, ctx.organization_id))


@agent_router.get("/workflows/{workflow_id}/events")
def get_workflow_events(
    workflow_id: str,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wf = _get_wf(db, workflow_id, ctx.organization_id)
    events = list(
        db.scalars(
            select(WorkflowEvent)
            .where(WorkflowEvent.workflow_id == wf.id, WorkflowEvent.organization_id == ctx.organization_id)
            .order_by(WorkflowEvent.created_at)
        )
    )
    return {
        "workflow_id": wf.id,
        "status": wf.status,
        "events": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "node_name": e.node_name,
                "payload": e.event_payload,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in events
        ],
    }
