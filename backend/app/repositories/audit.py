from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import AuditLog, WorkflowEvent


def record_audit_event(
    db: Session,
    *,
    organization_id: str,
    user_id: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = False,
) -> AuditLog:
    entry = AuditLog(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_json=metadata or {},
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    return entry


def record_workflow_event(
    db: Session,
    *,
    organization_id: str,
    workflow_id: str,
    event_type: str,
    node_name: str | None = None,
    payload: dict[str, Any] | None = None,
    commit: bool = True,
) -> WorkflowEvent:
    event = WorkflowEvent(
        organization_id=organization_id,
        workflow_id=workflow_id,
        event_type=event_type,
        node_name=node_name,
        event_payload=payload or {},
    )
    db.add(event)
    if commit:
        db.commit()
        db.refresh(event)
    return event
