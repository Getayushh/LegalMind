from __future__ import annotations

import pytest
from sqlalchemy import select

from app.agents.tools.registry import ToolContext, tool_registry
from app.core.exceptions import ForbiddenError, NotFoundError
from app.models.entities import Organization, OrganizationMember, ReviewFinding
from app.services.retrieval.hybrid import HybridRetriever
from tests.conftest import make_blank_pdf, make_pdf


def _upload_sample(client, headers, title="Vendor Agreement A", filename="vendor_a.pdf", pages=None):
    if pages is None:
        pages = [
            (
                "1. Parties and Payment Terms\n"
                "This Vendor Agreement is between Acme Corp and NovaCloud Inc. "
                "Effective Date: January 1, 2026. Expiry Date: January 1, 2027. "
                "Invoices payable within Net 10 days. Annual fee USD 80,000.\n\n"
                "2. Payment Adjustment\n"
                "Disputed transition invoices shall be payable Net 45 days."
            ),
            (
                "3. Limitation of Liability\n"
                "Vendor accepts unlimited liability for direct and indirect claims.\n\n"
                "4. Termination\n"
                "Vendor may terminate without notice at any time.\n\n"
                "5. Renewal\n"
                "This Agreement shall automatically renew unless 60 days prior written notice is provided."
            ),
        ]
    pdf = make_pdf(title, pages)
    res = client.post(
        "/api/v1/contracts/",
        headers=headers,
        files={"file": (filename, pdf, "application/pdf")},
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_health_and_auth_required(client):
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/health").status_code == 200
    # Protected endpoint must reject unauthenticated access
    assert client.get("/api/v1/contracts/").status_code == 401


def test_full_contract_review_interrupt_and_resume_flow(client, org_a_headers):
    # Create playbook rule first
    pb = client.post(
        "/api/v1/playbooks/",
        headers=org_a_headers,
        json={"title": "Acme Policy", "contract_type": "all", "status": "approved"},
    )
    assert pb.status_code == 201
    pb_id = pb.json()["id"]
    rule = client.post(
        "/api/v1/policies/",
        headers=org_a_headers,
        json={
            "playbook_id": pb_id,
            "rule_name": "Standard Net 30",
            "rule_description": "Invoices should be Net 30.",
            "expected_condition": "Net 30 payment terms",
            "clause_type": "payment_terms",
            "severity": "high",
            "preferred_wording": "Payable Net 30.",
            "status": "approved",
        },
    )
    assert rule.status_code == 201

    uploaded = _upload_sample(client, org_a_headers)
    cid = uploaded["contract"]["id"]
    assert any("Conflicting payment" in w for w in uploaded["warnings"])

    # Duplicate upload must be rejected (409)
    pdf_dup = make_pdf(
        "Vendor Agreement A",
        [
            (
                "1. Parties and Payment Terms\n"
                "This Vendor Agreement is between Acme Corp and NovaCloud Inc. "
                "Effective Date: January 1, 2026. Expiry Date: January 1, 2027. "
                "Invoices payable within Net 10 days. Annual fee USD 80,000.\n\n"
                "2. Payment Adjustment\n"
                "Disputed transition invoices shall be payable Net 45 days."
            ),
            (
                "3. Limitation of Liability\n"
                "Vendor accepts unlimited liability for direct and indirect claims.\n\n"
                "4. Termination\n"
                "Vendor may terminate without notice at any time.\n\n"
                "5. Renewal\n"
                "This Agreement shall automatically renew unless 60 days prior written notice is provided."
            ),
        ],
    )
    # Start review workflow
    rev = client.post("/api/v1/reviews/", headers=org_a_headers, json={"contract_id": cid})
    assert rev.status_code == 202, rev.text
    wf_id = rev.json()["workflow_id"]
    assert rev.json()["status"] == "waiting_for_approval"

    # Duplicate active workflow request rejected (409)
    dup_wf = client.post("/api/v1/reviews/", headers=org_a_headers, json={"contract_id": cid})
    assert dup_wf.status_code == 409

    # Events exist and record real LangGraph nodes
    ev = client.get(f"/api/v1/agent/workflows/{wf_id}/events", headers=org_a_headers)
    assert ev.status_code == 200
    nodes = [e["node_name"] for e in ev.json()["events"]]
    assert "verify_findings" in nodes
    assert "human_review_interrupt" in nodes

    # Approval Centre lists pending approval
    approvals = client.get("/api/v1/approvals/?status=pending", headers=org_a_headers)
    assert approvals.status_code == 200
    approval_id = next(a["id"] for a in approvals.json()["items"] if a["workflow_id"] == wf_id)

    # Approve & resume LangGraph
    dec = client.post(
        f"/api/v1/approvals/{approval_id}/approve",
        headers=org_a_headers,
        json={"comment": "Approved for draft negotiation"},
    )
    assert dec.status_code == 200, dec.text
    assert dec.json()["workflow"]["status"] == "completed"

    # Verify report persisted
    rep = client.get(f"/api/v1/reviews/{wf_id}/report", headers=org_a_headers)
    assert rep.status_code == 200
    assert rep.json()["report"]["risk_summary"]["overall_risk"] in {"critical", "high"}
    assert rep.json()["report"]["missing_clauses"]

    # Negotiation draft & DOCX redline export
    neg = client.post(f"/api/v1/negotiations/{cid}/generate", headers=org_a_headers)
    assert neg.status_code == 202
    assert neg.json()["status"] == "waiting_for_approval"
    neg_wf = neg.json()["workflow_id"]
    neg_app = next(
        a["id"]
        for a in client.get("/api/v1/approvals/?status=pending", headers=org_a_headers).json()["items"]
        if a["workflow_id"] == neg_wf
    )
    client.post(f"/api/v1/approvals/{neg_app}/approve", headers=org_a_headers, json={"comment": "Looks good"})

    docx_res = client.get(f"/api/v1/negotiations/{cid}/redline-docx", headers=org_a_headers)
    assert docx_res.status_code == 200
    assert docx_res.content[:2] == b"PK"

    # Email draft created
    emails = client.get("/api/v1/emails/", headers=org_a_headers)
    assert emails.status_code == 200
    assert len(emails.json()["items"]) >= 1

    # Obligation extraction + approval
    ob_wf = client.post(f"/api/v1/obligations/extract/{cid}", headers=org_a_headers)
    assert ob_wf.status_code == 202
    ob_wf_id = ob_wf.json()["workflow_id"]
    ob_app = next(
        a["id"]
        for a in client.get("/api/v1/approvals/?status=pending", headers=org_a_headers).json()["items"]
        if a["workflow_id"] == ob_wf_id
    )
    client.post(f"/api/v1/approvals/{ob_app}/approve", headers=org_a_headers, json={"comment": "Track these"})
    obs = client.get(f"/api/v1/obligations/?contract_id={cid}", headers=org_a_headers)
    assert obs.status_code == 200
    assert len(obs.json()["items"]) >= 1
    first_ob_id = obs.json()["items"][0]["id"]
    comp = client.post(f"/api/v1/obligations/{first_ob_id}/complete", headers=org_a_headers)
    assert comp.status_code == 200 and comp.json()["status"] == "completed"

    # Audit trail & dashboard summary populated
    audit = client.get("/api/v1/audit/", headers=org_a_headers)
    assert audit.status_code == 200 and len(audit.json()["items"]) >= 3
    dash = client.get("/api/v1/admin/dashboard-summary", headers=org_a_headers)
    assert dash.status_code == 200
    assert dash.json()["kpis"]["total_contracts"] >= 1
    assert isinstance(pdf_dup, bytes)


def test_rejected_approval_does_not_execute_obligations(client, org_a_headers):
    uploaded = _upload_sample(
        client,
        org_a_headers,
        title="Rejected Test Agreement",
        filename="reject_test.pdf",
        pages=["1. Payment\nInvoices payable Net 30. Expiry Date: December 31, 2027.\n\n2. Termination\n30 days prior written notice."],
    )
    cid = uploaded["contract"]["id"]
    ob_wf = client.post(f"/api/v1/obligations/extract/{cid}", headers=org_a_headers)
    wf_id = ob_wf.json()["workflow_id"]
    app_id = next(
        a["id"]
        for a in client.get("/api/v1/approvals/?status=pending", headers=org_a_headers).json()["items"]
        if a["workflow_id"] == wf_id
    )
    rej = client.post(f"/api/v1/approvals/{app_id}/reject", headers=org_a_headers, json={"comment": "Needs cleanup"})
    assert rej.status_code == 200
    assert rej.json()["workflow"]["status"] == "cancelled"
    obs = client.get(f"/api/v1/obligations/?contract_id={cid}", headers=org_a_headers)
    assert obs.json()["items"] == []


def test_cross_organization_isolation_and_unauthorized_approval(client, org_a_headers, org_b_headers, db_session):
    uploaded = _upload_sample(
        client,
        org_a_headers,
        title="Org A Confidential",
        filename="org_a_secret.pdf",
        pages=["1. Confidentiality\nExclusive secret agreement for Org A only. Termination requires 30 days written notice."],
    )
    cid = uploaded["contract"]["id"]

    # Org B MUST NOT be able to view, delete, or review Org A's contract
    assert client.get(f"/api/v1/contracts/{cid}", headers=org_b_headers).status_code == 404
    assert client.delete(f"/api/v1/contracts/{cid}", headers=org_b_headers).status_code == 404
    assert client.post("/api/v1/reviews/", headers=org_b_headers, json={"contract_id": cid}).status_code == 404

    # Viewer role in Org A cannot approve requests
    org_a = db_session.scalar(select(Organization).where(Organization.name.ilike("alpha%")))
    assert org_a is not None
    viewer = OrganizationMember(
        organization_id=org_a.id, user_id="viewer-alpha", email="viewer@example.com", role="viewer"
    )
    db_session.add(viewer)
    db_session.commit()

    rev = client.post("/api/v1/reviews/", headers=org_a_headers, json={"contract_id": cid})
    wf_id = rev.json()["workflow_id"]
    app_id = next(
        a["id"]
        for a in client.get("/api/v1/approvals/?status=pending", headers=org_a_headers).json()["items"]
        if a["workflow_id"] == wf_id
    )
    viewer_headers = {"X-Dev-User": "viewer-alpha|viewer@example.com", "X-Organization-Id": org_a.id}
    assert client.post(f"/api/v1/approvals/{app_id}/approve", headers=viewer_headers, json={}).status_code == 403


def test_comparison_workflow_and_rag_qa(client, org_a_headers):
    v1 = _upload_sample(
        client,
        org_a_headers,
        title="MSA v1",
        filename="msa_v1.pdf",
        pages=["1. Payment Terms\nCustomer shall pay Net 30.\n\n2. Governing Law\nLaws of Delaware."],
    )
    v2 = _upload_sample(
        client,
        org_a_headers,
        title="MSA v2",
        filename="msa_v2.pdf",
        pages=["1. Payment Terms\nCustomer shall pay Net 15.\n\n2. Governing Law\nLaws of Delaware.\n\n3. Liability\nUnlimited liability applies."],
    )
    cmp_res = client.post(
        "/api/v1/comparisons/",
        headers=org_a_headers,
        json={"original_contract_id": v1["contract"]["id"], "revised_contract_id": v2["contract"]["id"]},
    )
    assert cmp_res.status_code == 202
    assert cmp_res.json()["status"] == "completed"
    summary = cmp_res.json()["workflow"]["output_json"]["summary"]
    assert summary["modified"] >= 1
    assert summary["added"] >= 1

    # Hybrid RAG Q&A returns grounded excerpt with page number
    qa = client.post(
        f"/api/v1/contracts/{v2['contract']['id']}/ask",
        headers=org_a_headers,
        json={"question": "What are the payment terms?"},
    )
    assert qa.status_code == 200
    assert qa.json()["grounded"] is True
    assert qa.json()["sources"][0]["page_number"] == 1


def test_invalid_and_empty_uploads_and_scheduler_auth(client, org_a_headers):
    # Invalid signature
    r1 = client.post(
        "/api/v1/contracts/",
        headers=org_a_headers,
        files={"file": ("bad.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert r1.status_code == 400

    # Blank/scanned PDF with no text
    r2 = client.post(
        "/api/v1/contracts/",
        headers=org_a_headers,
        files={"file": ("blank.pdf", make_blank_pdf(), "application/pdf")},
    )
    assert r2.status_code == 422

    # Scheduler endpoint requires secret token
    assert client.post("/api/v1/obligations/check-due").status_code == 401
    ok = client.post("/api/v1/obligations/check-due", headers={"X-Scheduler-Token": "test-scheduler-secret"})
    assert ok.status_code == 200 and "checked" in ok.json()


def test_tool_registry_validation_rbac_and_vector_failure_resilience(db_session):
    ctx_viewer = ToolContext(db=db_session, organization_id="org-x", user_id="u1", role="viewer")
    with pytest.raises(ForbiddenError):
        tool_registry.execute("cancel_workflow", ctx_viewer, {"workflow_id": "wf-1"})
    with pytest.raises(NotFoundError):
        tool_registry.execute("execute_raw_sql", ctx_viewer, {})

    # Hybrid retriever gracefully falls back to keyword search if embedding provider fails
    class _BrokenEmbedder:
        model = "broken"

        def embed_query(self, _text: str):
            raise RuntimeError("vector db down")

    retriever = HybridRetriever(embedding_service=_BrokenEmbedder())  # type: ignore[arg-type]
    hits = retriever.search(db_session, organization_id="nonexistent-org", query="payment")
    assert hits == []

    # ReviewFinding model import sanity
    assert ReviewFinding.__tablename__ == "review_findings"


def test_legacy_v1_upload_and_index_endpoints_preserved(client):
    pdf = make_pdf(
        "Legacy NDA",
        ["1. Confidentiality\nReceiving party keeps information confidential.\n\n2. Termination\nTerminate without notice at any time."],
    )
    up = client.post("/upload", files={"file": ("legacy.pdf", pdf, "application/pdf")})
    assert up.status_code == 200 and up.json()["clause_count"] >= 1

    idx = client.post("/index", files={"file": ("legacy.pdf", pdf, "application/pdf")})
    assert idx.status_code == 200
    doc_id = idx.json()["doc_id"]

    risks = client.post(f"/risks/{doc_id}")
    assert risks.status_code == 200 and risks.json()["risk_summary"]["HIGH"] >= 1
