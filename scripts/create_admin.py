"""
Assign an admin/owner/legal_reviewer role to a Firebase user UID.

Usage:
  backend/venv/bin/python scripts/create_admin.py --user-id <uid> --email <email> --org-name "My Org" --role owner
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.db.session import SessionLocal, init_db  # noqa: E402
from app.models.entities import Organization, OrganizationMember  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user-id", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--org-name", default="LegalMind Organization")
    parser.add_argument("--role", choices=["owner", "admin", "legal_reviewer", "manager", "viewer"], default="owner")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    try:
        org = db.scalar(select(Organization).where(Organization.name == args.org_name))
        if not org:
            org = Organization(name=args.org_name)
            db.add(org)
            db.flush()
        member = db.scalar(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org.id,
                OrganizationMember.user_id == args.user_id,
            )
        )
        if member:
            member.role = args.role
            member.email = args.email
        else:
            member = OrganizationMember(
                organization_id=org.id,
                user_id=args.user_id,
                email=args.email,
                role=args.role,
            )
            db.add(member)
        db.commit()
        print(f"Configured {args.email} ({args.user_id}) as '{args.role}' in org '{org.name}' ({org.id}).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
