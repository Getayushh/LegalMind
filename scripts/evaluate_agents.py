"""
Real Synthetic Benchmark Evaluation Script for LegalMind 2.0.
Generates 35 synthetic contracts (NDAs, vendor, SaaS, service, employment) with
known ground-truth issues and measures:
  - Contract classification accuracy
  - Clause extraction recall
  - Risk detection precision & recall
  - Evidence citation verbatim verification rate
  - Deadline/notice extraction accuracy
  - Workflow completion & approval interrupt enforcement

No invented scores — outputs real measured results only!
Usage:
  backend/venv/bin/python scripts/evaluate_agents.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import fitz

# Run against isolated temp SQLite DB with deterministic local-hash embeddings
_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TMP_DB.close()
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.name}"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["EMBEDDING_PROVIDER"] = "local-hash"
os.environ["ALLOW_DEV_AUTH_BYPASS"] = "true"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.agents.graphs.runner import resume_workflow, start_workflow  # noqa: E402
from app.db.session import SessionLocal, init_db, reset_db_cache  # noqa: E402
from app.models.entities import (  # noqa: E402
    Organization,
    OrganizationMember,
    ReviewFinding,
)
from app.services.contracts.ingestion_service import ingest_contract_document  # noqa: E402
from app.services.extraction.dates import extract_notice_days  # noqa: E402


def build_pdf(title: str, body: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 56), title, fontsize=13, fontname="helv")
    page.insert_textbox(fitz.Rect(50, 80, 545, 760), body, fontsize=10, fontname="helv")
    data = doc.tobytes()
    doc.close()
    return data


def generate_benchmark_corpus() -> list[dict]:
    """35 synthetic contracts spanning 5 contract categories with ground-truth labels."""
    corpus: list[dict] = []
    types = ["nda", "vendor_agreement", "saas_agreement", "service_agreement", "employment_agreement"]

    for i in range(35):
        ctype = types[i % len(types)]
        has_unlimited_liability = (i % 3 == 0)
        has_no_notice_term = (i % 4 == 0)
        has_auto_renew = (i % 2 == 0)
        has_short_payment = (i % 5 == 0)
        has_blank = (i % 7 == 0)
        notice_days = 30 + (i % 3) * 15 if (i % 2 == 0) else 60

        sections: list[str] = []
        expected_risks: set[str] = set()
        expected_clauses: set[str] = set()

        if ctype == "nda":
            title = f"Mutual Non-Disclosure Agreement #{i + 1}"
            sections.append(
                f"1. Confidentiality\nThis Non-Disclosure Agreement between Alpha Co and Beta {i} LLC "
                "requires each Receiving Party to keep proprietary information confidential for 3 years."
            )
            expected_clauses.add("confidentiality")
        elif ctype == "vendor_agreement":
            title = f"Master Vendor Agreement #{i + 1}"
            pay_term = "Net 10" if has_short_payment else "Net 30"
            if has_short_payment:
                expected_risks.add("payment_terms")
            sections.append(
                f"1. Payment Terms\nVendor Agreement between Alpha Co and Supplier {i}. "
                f"All invoices payable within {pay_term} days. Annual value USD {50000 + i * 1000}."
            )
            expected_clauses.add("payment_terms")
        elif ctype == "saas_agreement":
            title = f"Enterprise SaaS Subscription Agreement #{i + 1}"
            sections.append(
                f"1. SaaS Services and SLA\nCloud services subscription between Alpha Co and SaaS Vendor {i}. "
                "Vendor maintains 99.9% uptime SLA and GDPR personal data protection."
            )
            expected_clauses.update({"sla", "data_protection"})
        elif ctype == "service_agreement":
            title = f"Master Services Agreement #{i + 1}"
            sections.append(
                f"1. Scope of Services\nProfessional services statement of work between Alpha Co and Firm {i}. "
                "Deliverables shall be provided on schedule."
            )
            expected_clauses.add("scope_of_services")
        else:
            title = f"Employment Agreement #{i + 1}"
            sections.append(
                f"1. Compensation\nThis Employment Agreement covers Employee #{i} base salary of USD 95,000 "
                "with at-will employment terms."
            )
            expected_clauses.add("payment_terms")

        if has_unlimited_liability:
            sections.append(
                "2. Limitation of Liability\nProvider accepts unlimited liability for all direct and indirect claims."
            )
            expected_risks.add("limitation_of_liability")
            expected_clauses.add("limitation_of_liability")

        if has_no_notice_term:
            sections.append(
                "3. Termination\nCompany may terminate without notice at any time."
            )
            expected_risks.add("termination")
            expected_clauses.add("termination")
        else:
            sections.append(
                f"3. Termination\nEither party may terminate upon {notice_days} days prior written notice."
            )
            expected_clauses.add("termination")

        if has_auto_renew:
            sections.append(
                f"4. Renewal\nThis Agreement shall automatically renew unless {notice_days} days prior written notice is given."
            )
            expected_risks.add("renewal")
            expected_clauses.add("renewal")

        if has_blank:
            sections.append(
                "5. Governing Law\nThis Agreement is governed by the laws of the State of _________."
            )
            expected_risks.add("incomplete_fields")
        else:
            sections.append(
                "5. Governing Law\nThis Agreement shall be governed by the laws of Delaware."
            )
            expected_clauses.add("governing_law")

        corpus.append(
            {
                "filename": f"eval_{i + 1}_{ctype}.pdf",
                "title": title,
                "body": "\n\n".join(sections),
                "expected_type": ctype,
                "expected_risks": expected_risks,
                "expected_clauses": expected_clauses,
                "expected_notice_days": notice_days if not has_no_notice_term else None,
            }
        )
    return corpus


def run_evaluation() -> dict:
    reset_db_cache()
    init_db()
    db = SessionLocal()
    try:
        org = Organization(name="Benchmark Eval Org")
        db.add(org)
        db.flush()
        db.add(
            OrganizationMember(
                organization_id=org.id, user_id="eval-user", email="eval@local", role="owner"
            )
        )
        db.commit()

        corpus = generate_benchmark_corpus()
        cls_correct = 0
        tp = fp = fn = 0
        ev_total = ev_verified = 0
        notice_total = notice_correct = 0
        clause_expected_total = clause_found_total = 0
        wf_paused_properly = 0
        wf_completed = 0

        for item in corpus:
            pdf = build_pdf(item["title"], item["body"])
            c, _, _, _ = ingest_contract_document(
                db,
                organization_id=org.id,
                user_id="eval-user",
                filename=item["filename"],
                data=pdf,
                is_synthetic=True,
            )
            if c.contract_type == item["expected_type"]:
                cls_correct += 1

            # Clause recall check
            from app.models.entities import ClauseRecord

            actual_clause_types = {
                cl.clause_type
                for cl in db.scalars(select(ClauseRecord).where(ClauseRecord.contract_id == c.id))
            }
            for ec in item["expected_clauses"]:
                clause_expected_total += 1
                if ec in actual_clause_types:
                    clause_found_total += 1

            # Notice deadline extraction check
            if item["expected_notice_days"] is not None:
                notice_total += 1
                if extract_notice_days(item["body"]) == item["expected_notice_days"]:
                    notice_correct += 1

            # Full LangGraph review workflow (pause + resume)
            wf = start_workflow(
                db,
                workflow_type="contract_review",
                organization_id=org.id,
                user_id="eval-user",
                role="owner",
                contract_id=c.id,
            )
            if wf.status == "waiting_for_approval":
                wf_paused_properly += 1
                wf = resume_workflow(
                    db,
                    workflow_id=wf.id,
                    organization_id=org.id,
                    user_id="eval-user",
                    role="owner",
                    decision="approved",
                    comment="benchmark signoff",
                )
            if wf.status == "completed":
                wf_completed += 1

            findings = list(
                db.scalars(
                    select(ReviewFinding).where(
                        ReviewFinding.workflow_id == wf.id,
                        ReviewFinding.verification_status != "rejected",
                    )
                )
            )
            detected_cats = {
                f.category
                for f in findings
                if f.category in {"limitation_of_liability", "termination", "renewal", "payment_terms", "incomplete_fields"}
            }
            exp_r = item["expected_risks"]
            tp += len(detected_cats & exp_r)
            fp += len(detected_cats - exp_r)
            fn += len(exp_r - detected_cats)

            for f in findings:
                if f.evidence_text:
                    ev_total += 1
                    if f.verification_status == "verified":
                        ev_verified += 1

        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        metrics = {
            "corpus_size": len(corpus),
            "mode": "deterministic_rules_and_local_hash_mock_llm",
            "classification_accuracy": round(cls_correct / len(corpus), 4),
            "clause_extraction_recall": round(clause_found_total / clause_expected_total, 4),
            "risk_precision": round(precision, 4),
            "risk_recall": round(recall, 4),
            "risk_tp_fp_fn": {"tp": tp, "fp": fp, "fn": fn},
            "evidence_citation_verification_rate": round(ev_verified / ev_total, 4) if ev_total else 0.0,
            "notice_period_extraction_accuracy": round(notice_correct / notice_total, 4) if notice_total else 0.0,
            "approval_interrupt_enforcement_rate": round(wf_paused_properly / len(corpus), 4),
            "workflow_completion_rate": round(wf_completed / len(corpus), 4),
        }
        return metrics
    finally:
        db.close()
        try:
            Path(_TMP_DB.name).unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == "__main__":
    result = run_evaluation()
    print(json.dumps(result, indent=2))
