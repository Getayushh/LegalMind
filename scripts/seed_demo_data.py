"""
Seed clearly labeled SYNTHETIC demonstration data into LegalMind 2.0.
Never run against a real customer's production organization!

Usage (from repo root):
  backend/venv/bin/python scripts/seed_demo_data.py
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import fitz  # PyMuPDF

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.db.session import SessionLocal, init_db  # noqa: E402
from app.models.entities import (  # noqa: E402
    Obligation,
    Organization,
    OrganizationMember,
    PolicyPlaybook,
    PolicyRule,
)
from app.services.contracts.ingestion_service import ingest_contract_document  # noqa: E402


def make_pdf_bytes(title: str, pages_text: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages_text:
        page = doc.new_page()
        page.insert_text((50, 56), title, fontsize=14, fontname="helv")
        page.insert_textbox(fitz.Rect(50, 82, 545, 760), text, fontsize=10, fontname="helv")
    data = doc.tobytes()
    doc.close()
    return data


SYNTHETIC_CONTRACTS = [
    (
        "synthetic_vendor_services_agreement.pdf",
        "Vendor Services Agreement (SYNTHETIC DEMO)",
        [
            (
                "1. Parties and Scope of Services\n"
                "This Vendor Services Agreement is entered into between Acme Corp (Customer) and "
                "NovaCloud Systems Inc. (Vendor) effective January 15, 2026.\n\n"
                "2. Payment Terms\n"
                "Customer shall pay all undisputed invoices within Net 10 days of receipt. "
                "Total annual contract value is USD 120,000.\n\n"
                "3. Term and Automatic Renewal\n"
                "This Agreement expires on January 15, 2027 and shall automatically renew for "
                "successive one-year terms unless either party provides 60 days prior written notice."
            ),
            (
                "4. Limitation of Liability\n"
                "Vendor accepts unlimited liability for direct damages and indirect claims arising "
                "from service disruptions. No liability cap applies to any breach.\n\n"
                "5. Indemnification\n"
                "Customer shall indemnify and hold harmless Vendor against all claims, losses, damages, "
                "and costs arising from Customer's use of the services.\n\n"
                "6. Termination\n"
                "Vendor may terminate without notice at any time for convenience.\n\n"
                "7. Confidentiality\n"
                "Each party agrees to keep Confidential Information strictly confidential for 3 years "
                "following expiration of this Agreement.\n\n"
                "8. Governing Law\n"
                "This Agreement shall be governed by the laws of Delaware."
            ),
        ],
    ),
    (
        "synthetic_saas_subscription_agreement.pdf",
        "Enterprise SaaS Subscription Agreement (SYNTHETIC DEMO)",
        [
            (
                "1. SaaS Services and SLA\n"
                "CloudMetrics LLC provides SaaS analytics software between BetaLabs Inc. and CloudMetrics LLC. "
                "Effective Date: March 1, 2026. Expiry Date: March 1, 2027. "
                "Vendor warrants 99.9% monthly uptime SLA with quarterly report deliverables.\n\n"
                "2. Payment Terms\n"
                "Fees are USD 48,000 annually, payable Net 30 from invoice date.\n\n"
                "3. Data Protection and Security\n"
                "Vendor shall maintain SOC 2 security obligations and GDPR personal data protection safeguards.\n\n"
                "4. Renewal and Termination\n"
                "Agreement automatically renews annually unless written notice is given 30 days prior. "
                "Either party may terminate for cause upon 30 days written notice.\n\n"
                "5. Confidentiality\n"
                "Both parties shall maintain strict confidentiality of proprietary information."
            ),
        ],
    ),
    (
        "synthetic_mutual_nda.pdf",
        "Mutual Non-Disclosure Agreement (SYNTHETIC DEMO)",
        [
            (
                "1. Confidentiality Obligations\n"
                "This Mutual Non-Disclosure Agreement is between Acme Corp and OrbitAI Ventures. "
                "Effective Date: February 1, 2026. Expiry Date: February 1, 2028. "
                "Each Receiving Party shall keep Confidential Information confidential and use it only "
                "to evaluate a potential partnership.\n\n"
                "2. Termination\n"
                "Either party may terminate this Agreement upon 30 days prior written notice. "
                "Confidentiality survives for 3 years after termination.\n\n"
                "3. Governing Law\n"
                "This Agreement shall be governed by the laws of New York."
            ),
        ],
    ),
]


def seed() -> None:
    init_db()
    db = SessionLocal()
    try:
        org = db.scalar(select(Organization).where(Organization.name == "Acme Demo Legal Ops (SYNTHETIC)"))
        if not org:
            org = Organization(name="Acme Demo Legal Ops (SYNTHETIC)")
            db.add(org)
            db.flush()
            db.add(
                OrganizationMember(
                    organization_id=org.id,
                    user_id="demo-owner",
                    email="demo@legalmind.example",
                    role="owner",
                )
            )
            db.commit()
            db.refresh(org)

        # Playbook & policies
        pb = db.scalar(
            select(PolicyPlaybook).where(PolicyPlaybook.organization_id == org.id)
        )
        if not pb:
            pb = PolicyPlaybook(
                organization_id=org.id,
                title="Standard Vendor & SaaS Playbook (SYNTHETIC)",
                description="Baseline demo policies for LegalMind 2.0.",
                contract_type="all",
                status="approved",
                created_by="demo-owner",
            )
            db.add(pb)
            db.flush()
            sample_rules = [
                ("Standard Net 30 Payment Terms", "Payment terms must be at least Net 30.", "payment_terms", "high", "All undisputed invoices shall be payable within thirty (30) days (Net 30)."),
                ("Liability Cap Required", "Unlimited liability is prohibited without executive legal review.", "limitation_of_liability", "critical", "Aggregate liability shall not exceed 12 months of fees paid."),
                ("Auto-Renewal Opt-Out Notice", "All auto-renewal clauses must specify at least 30 days notice.", "renewal", "medium", "Either party may opt out of renewal with 30 days prior written notice."),
                ("Mutual Termination Notice", "Unilateral termination without notice is not permitted.", "termination", "high", "Either party may terminate upon 30 days prior written notice."),
            ]
            for name, cond, ctype, sev, wording in sample_rules:
                db.add(
                    PolicyRule(
                        organization_id=org.id,
                        playbook_id=pb.id,
                        rule_name=name,
                        rule_description=cond,
                        expected_condition=cond,
                        clause_type=ctype,
                        severity=sev,
                        preferred_wording=wording,
                        status="approved",
                        created_by="demo-owner",
                    )
                )
            db.commit()

        first_contract_id = None
        for filename, title, pages in SYNTHETIC_CONTRACTS:
            pdf_bytes = make_pdf_bytes(title, pages)
            try:
                c, clauses_n, _, _ = ingest_contract_document(
                    db,
                    organization_id=org.id,
                    user_id="demo-owner",
                    filename=filename,
                    data=pdf_bytes,
                    title_override=title,
                    is_synthetic=True,
                )
                print(f"Seeded contract: {c.title} ({clauses_n} clauses)")
                first_contract_id = first_contract_id or c.id
            except Exception as exc:
                print(f"Skipped {filename}: {exc}")

        if first_contract_id:
            existing_obs = db.scalar(select(Obligation).where(Obligation.organization_id == org.id))
            if not existing_obs:
                today = date.today()
                db.add_all(
                    [
                        Obligation(
                            organization_id=org.id,
                            contract_id=first_contract_id,
                            title="Quarterly Vendor SLA Review (SYNTHETIC)",
                            description="Review uptime metrics and invoice reconciliation.",
                            category="sla",
                            responsible_party="Procurement Team",
                            due_date=today + timedelta(days=10),
                            reminder_date=today + timedelta(days=3),
                            priority="medium",
                            status="due_soon",
                            source_clause="Vendor warrants 99.9% monthly uptime SLA.",
                            source_page=1,
                            verification_status="verified",
                        ),
                        Obligation(
                            organization_id=org.id,
                            contract_id=first_contract_id,
                            title="Auto-Renewal Opt-Out Notice Window (SYNTHETIC)",
                            description="Send written notice 60 days prior to expiry if not renewing.",
                            category="renewal",
                            responsible_party="Legal Ops",
                            due_date=today + timedelta(days=45),
                            reminder_date=today + timedelta(days=30),
                            priority="high",
                            status="upcoming",
                            source_clause="60 days prior written notice",
                            source_page=1,
                            verification_status="verified",
                        ),
                    ]
                )
                db.commit()
                print("Seeded sample synthetic obligations.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
