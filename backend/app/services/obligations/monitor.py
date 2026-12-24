from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Obligation
from app.services.extraction.dates import classify_obligation_status


def refresh_obligation_statuses(
    db: Session,
    *,
    organization_id: str | None = None,
    today: date | None = None,
) -> dict[str, int]:
    """
    Deterministic sweep over stored obligations — safe to run on dashboard load
    and via protected cron/GitHub Actions endpoint without any background daemon.
    """
    stmt = select(Obligation).where(Obligation.status.notin_(["completed", "dismissed"]))
    if organization_id:
        stmt = stmt.where(Obligation.organization_id == organization_id)

    items = list(db.scalars(stmt))
    updated = 0
    counts = {"upcoming": 0, "due_soon": 0, "overdue": 0, "needs_verification": 0}
    ref = today or date.today()

    for ob in items:
        new_status = classify_obligation_status(
            ob.due_date,
            current_status=ob.status,
            verification_status=ob.verification_status,
            today=ref,
        )
        if new_status != ob.status:
            ob.status = new_status
            updated += 1
        counts[new_status] = counts.get(new_status, 0) + 1

    if updated:
        db.commit()

    return {
        "checked": len(items),
        "updated": updated,
        **counts,
    }
