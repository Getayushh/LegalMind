from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.firebase import VerifiedIdentity, verify_firebase_id_token
from app.config.settings import get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import ADMIN_ROLES, APPROVER_ROLES, EDITOR_ROLES, has_role
from app.db.session import get_db
from app.models.entities import Organization, OrganizationMember


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    email: str | None
    organization_id: str
    organization_name: str
    role: str
    auth_mode: str = "firebase"


def _resolve_identity(authorization: str | None, x_dev_user: str | None) -> VerifiedIdentity:
    settings = get_settings()

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token:
            return verify_firebase_id_token(token)

    # Strictly gated dev/test bypass — impossible in production
    if (
        settings.allow_dev_auth_bypass
        and settings.app_env in {"development", "test"}
        and x_dev_user
    ):
        parts = x_dev_user.split("|", 1)
        uid = parts[0].strip()
        email = parts[1].strip() if len(parts) > 1 else f"{uid}@local.legalmind"
        if uid:
            return VerifiedIdentity(user_id=uid, email=email, name=uid, provider="dev")

    raise UnauthorizedError("Authentication required. Provide a valid Bearer token.")


def get_current_user(
    authorization: str | None = Header(default=None),
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
    x_dev_user: str | None = Header(default=None, alias="X-Dev-User"),
    db: Session = Depends(get_db),
) -> AuthContext:
    identity = _resolve_identity(authorization, x_dev_user)

    memberships = list(
        db.scalars(
            select(OrganizationMember).where(OrganizationMember.user_id == identity.user_id)
        )
    )

    if not memberships:
        # Auto-provision a personal workspace for newly authenticated Firebase users
        org_name = (
            f"{identity.email.split('@')[0]}'s Workspace"
            if identity.email and "@" in identity.email
            else "My Legal Workspace"
        )
        org = Organization(name=org_name)
        db.add(org)
        db.flush()
        member = OrganizationMember(
            organization_id=org.id,
            user_id=identity.user_id,
            email=identity.email,
            role="owner",
        )
        db.add(member)
        db.commit()
        db.refresh(org)
        return AuthContext(
            user_id=identity.user_id,
            email=identity.email,
            organization_id=org.id,
            organization_name=org.name,
            role=member.role,
            auth_mode=identity.provider,
        )

    selected: OrganizationMember | None = None
    if x_organization_id:
        selected = next((m for m in memberships if m.organization_id == x_organization_id), None)
        if not selected:
            raise ForbiddenError("You do not belong to the requested organization.")
    else:
        selected = memberships[0]

    org = db.get(Organization, selected.organization_id)
    if not org:
        raise ForbiddenError("Organization not found.")

    return AuthContext(
        user_id=identity.user_id,
        email=identity.email,
        organization_id=org.id,
        organization_name=org.name,
        role=selected.role,
        auth_mode=identity.provider,
    )


def require_editor(ctx: AuthContext = Depends(get_current_user)) -> AuthContext:
    if not has_role(ctx.role, EDITOR_ROLES):
        raise ForbiddenError("This action requires manager, legal reviewer, admin, or owner role.")
    return ctx


def require_approver(ctx: AuthContext = Depends(get_current_user)) -> AuthContext:
    if not has_role(ctx.role, APPROVER_ROLES):
        raise ForbiddenError("Only legal reviewers, admins, or owners can approve or reject actions.")
    return ctx


def require_admin(ctx: AuthContext = Depends(get_current_user)) -> AuthContext:
    if not has_role(ctx.role, ADMIN_ROLES):
        raise ForbiddenError("This action requires admin or owner role.")
    return ctx
