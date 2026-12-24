from fastapi import APIRouter

from app.api.v1.core_routes import auth_router, contracts_router, health_router, orgs_router
from app.api.v1.investigation_routes import investigation_router
from app.api.v1.ops_routes import (
    admin_router,
    audit_router,
    emails_router,
    obligations_router,
    playbooks_router,
    policies_router,
)
from app.api.v1.workflow_routes import (
    agent_router,
    approvals_router,
    comparisons_router,
    negotiations_router,
    reviews_router,
)

api_v1_router = APIRouter(prefix="/api/v1")
for sub_router in (
    health_router,
    auth_router,
    orgs_router,
    contracts_router,
    investigation_router,
    reviews_router,
    negotiations_router,
    comparisons_router,
    obligations_router,
    approvals_router,
    playbooks_router,
    policies_router,
    emails_router,
    agent_router,
    audit_router,
    admin_router,
):
    api_v1_router.include_router(sub_router)

__all__ = ["api_v1_router"]
