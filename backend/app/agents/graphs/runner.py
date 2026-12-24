from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.checkpointer.factory import get_checkpointer
from app.agents.graphs.comparison_graph import build_contract_comparison_graph
from app.agents.graphs.negotiation_graph import build_negotiation_graph
from app.agents.graphs.obligation_graph import build_obligation_monitoring_graph
from app.agents.graphs.review_graph import build_contract_review_graph
from app.agents.runtime import bind_runtime, unbind_runtime
from app.config.settings import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.models.entities import WorkflowRun
from app.repositories.audit import record_workflow_event
from app.services.llm.router import LLMRouter

logger = logging.getLogger(__name__)

GRAPH_BUILDERS = {
    "contract_review": build_contract_review_graph,
    "contract_comparison": build_contract_comparison_graph,
    "obligation_monitoring": build_obligation_monitoring_graph,
    "negotiation": build_negotiation_graph,
}


def start_workflow(
    db: Session,
    *,
    workflow_type: str,
    organization_id: str,
    user_id: str,
    role: str,
    contract_id: str | None = None,
    input_data: dict[str, Any] | None = None,
    llm_router: LLMRouter | None = None,
    prevent_duplicate: bool = True,
) -> WorkflowRun:
    if workflow_type not in GRAPH_BUILDERS:
        raise ValueError(f"Unsupported workflow type: {workflow_type}")

    if prevent_duplicate and contract_id:
        active = db.scalar(
            select(WorkflowRun).where(
                WorkflowRun.organization_id == organization_id,
                WorkflowRun.contract_id == contract_id,
                WorkflowRun.workflow_type == workflow_type,
                WorkflowRun.status.in_(["pending", "running", "waiting_for_approval"]),
            )
        )
        if active:
            raise ConflictError(
                f"An active '{workflow_type}' workflow already exists for this contract.",
                details={"workflow_id": active.id, "status": active.status},
            )

    wf_id = str(uuid.uuid4())
    thread_id = f"{workflow_type}:{wf_id}"
    wf = WorkflowRun(
        id=wf_id,
        organization_id=organization_id,
        contract_id=contract_id,
        workflow_type=workflow_type,
        status="running",
        current_step="start",
        thread_id=thread_id,
        initiated_by=user_id,
        input_json=input_data or {},
    )
    db.add(wf)
    db.commit()
    db.refresh(wf)

    record_workflow_event(
        db,
        organization_id=organization_id,
        workflow_id=wf.id,
        event_type="workflow_started",
        node_name="START",
        payload={"workflow_type": workflow_type, "contract_id": contract_id},
    )

    initial_state: dict[str, Any] = {
        "organization_id": organization_id,
        "user_id": user_id,
        "contract_id": contract_id or "",
        "workflow_id": wf.id,
        "workflow_type": workflow_type,
        "input_data": input_data or {},
        "messages": [],
        "retry_count": 0,
        "error_messages": [],
        "execution_metadata": {},
        **(input_data or {}),
    }

    settings = get_settings()
    bind_runtime(
        db=db,
        organization_id=organization_id,
        user_id=user_id,
        role=role,
        workflow_id=wf.id,
        llm_router=llm_router,
    )
    try:
        with get_checkpointer() as checkpointer:
            compiled = GRAPH_BUILDERS[workflow_type](checkpointer)
            config = {
                "configurable": {"thread_id": thread_id},
                "recursion_limit": settings.agent_max_steps,
            }
            compiled.invoke(initial_state, config=config)
    except Exception as exc:
        logger.exception("Workflow %s failed: %s", wf.id, type(exc).__name__)
        db.refresh(wf)
        wf.status = "failed"
        wf.error_message = str(exc)[:500]
        wf.completed_at = datetime.now(timezone.utc)
        record_workflow_event(
            db,
            organization_id=organization_id,
            workflow_id=wf.id,
            event_type="workflow_failed",
            node_name=wf.current_step,
            payload={"error_type": type(exc).__name__},
        )
        db.commit()
    finally:
        unbind_runtime(wf.id)

    db.refresh(wf)
    return wf


def resume_workflow(
    db: Session,
    *,
    workflow_id: str,
    organization_id: str,
    user_id: str,
    role: str,
    decision: str,
    comment: str = "",
    llm_router: LLMRouter | None = None,
) -> WorkflowRun:
    wf = db.scalar(
        select(WorkflowRun).where(
            WorkflowRun.id == workflow_id,
            WorkflowRun.organization_id == organization_id,
        )
    )
    if not wf:
        raise NotFoundError("Workflow run not found.")
    if wf.status != "waiting_for_approval":
        raise ConflictError(f"Workflow is '{wf.status}' and cannot be resumed from approval.")

    wf.status = "running"
    db.commit()

    record_workflow_event(
        db,
        organization_id=organization_id,
        workflow_id=wf.id,
        event_type="approval_resumed",
        node_name=wf.current_step,
        payload={"decision": decision, "reviewer": user_id},
    )

    settings = get_settings()
    bind_runtime(
        db=db,
        organization_id=organization_id,
        user_id=user_id,
        role=role,
        workflow_id=wf.id,
        llm_router=llm_router,
    )
    try:
        with get_checkpointer() as checkpointer:
            compiled = GRAPH_BUILDERS[wf.workflow_type](checkpointer)
            config = {
                "configurable": {"thread_id": wf.thread_id},
                "recursion_limit": settings.agent_max_steps,
            }
            existing_tuple = checkpointer.get_tuple(config)
            if existing_tuple is None:
                raise RuntimeError(
                    "Saved workflow checkpoint not found for this thread. "
                    "Please start a new review workflow."
                )
            compiled.invoke(
                Command(resume={"decision": decision, "comment": comment}),
                config=config,
            )
    except Exception as exc:
        logger.exception("Workflow resume %s failed: %s", wf.id, type(exc).__name__)
        db.refresh(wf)
        wf.status = "failed"
        wf.error_message = str(exc)[:500]
        wf.completed_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        unbind_runtime(wf.id)

    db.refresh(wf)
    return wf
