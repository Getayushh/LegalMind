"""Standalone Investigation Agent API route with dedicated per-user rate limiting."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.graphs.investigation_graph import run_contract_investigation
from app.auth.dependencies import AuthContext, get_current_user
from app.config.settings import get_settings
from app.core.security import InMemoryRateLimiter
from app.db.session import get_db
from app.services.llm.base import LLMProviderError, RateLimitLLMError

investigation_router = APIRouter(prefix="/contracts", tags=["investigation"])

# Dedicated sliding-window limiter protecting free-tier LLM RPM quota
_investigation_limiter: InMemoryRateLimiter | None = None


def get_investigation_limiter() -> InMemoryRateLimiter:
    global _investigation_limiter
    settings = get_settings()
    if (
        _investigation_limiter is None
        or _investigation_limiter.max_requests != settings.investigate_rate_limit_per_minute
    ):
        _investigation_limiter = InMemoryRateLimiter(
            max_requests=settings.investigate_rate_limit_per_minute,
            window_seconds=60,
        )
    return _investigation_limiter


class InvestigateRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1500)


@investigation_router.post("/{contract_id}/investigate")
def investigate_contract(
    contract_id: str,
    payload: InvestigateRequest,
    response: Response,
    ctx: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    limiter = get_investigation_limiter()
    limit_key = f"{ctx.organization_id}:{ctx.user_id}"
    allowed, remaining, retry_after = limiter.check(limit_key)
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={
                "error": {
                    "code": "rate_limited",
                    "message": (
                        f"Investigation rate limit exceeded ({limiter.max_requests} requests/minute) "
                        f"to protect free-tier AI quotas. Please retry in {retry_after}s."
                    ),
                },
                "detail": f"Rate limit exceeded. Retry in {retry_after}s.",
            },
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limiter.max_requests),
                "X-RateLimit-Remaining": "0",
            },
        )

    try:
        wf = run_contract_investigation(
            db,
            organization_id=ctx.organization_id,
            user_id=ctx.user_id,
            role=ctx.role,
            contract_id=contract_id,
            question=payload.question,
        )
    except RateLimitLLMError as exc:
        return JSONResponse(
            status_code=429,
            content={
                "error": {"code": "llm_rate_limited", "message": str(exc)},
                "detail": str(exc),
            },
            headers={"Retry-After": "15"},
        )
    except LLMProviderError as exc:
        return JSONResponse(
            status_code=503,
            content={
                "error": {"code": "llm_unavailable", "message": str(exc)},
                "detail": str(exc),
            },
        )

    out = wf.output_json or {}
    response.headers["X-RateLimit-Limit"] = str(limiter.max_requests)
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    return {
        "workflow_id": wf.id,
        "status": wf.status,
        "answer": out.get("answer", ""),
        "tool_trace": out.get("tool_trace", []),
        "verified_citations": out.get("verified_citations", []),
        "turns_used": out.get("turns_used", 0),
        "provider": out.get("provider", ""),
        "rate_limit": {
            "limit_per_minute": limiter.max_requests,
            "remaining": remaining,
        },
        "disclaimer": "Automated read-only investigation only — not legal advice.",
    }
