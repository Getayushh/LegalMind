from __future__ import annotations

from langchain_core.messages import AIMessage
from sqlalchemy import select

from app.agents.graphs.investigation_graph import (
    READ_ONLY_TOOL_NAMES,
    run_contract_investigation,
)
from app.api.v1.investigation_routes import get_investigation_limiter
from app.core.security import InMemoryRateLimiter
from app.models.entities import Organization
from tests.conftest import make_pdf


def _upload_investigation_contract(client, headers, title="Cloud Vendor MSA"):
    pdf = make_pdf(
        title,
        [
            (
                "1. Term and Expiry\n"
                "This Vendor Agreement is between Acme Corp and CloudScale Ltd. "
                "Effective Date: January 1, 2026. Expiry Date: December 31, 2026."
            ),
            (
                "2. Termination Notice\n"
                "Either party may terminate upon 60 days prior written notice before expiry."
            ),
        ],
    )
    res = client.post(
        "/api/v1/contracts/",
        headers=headers,
        files={"file": ("cloud_msa.pdf", pdf, "application/pdf")},
    )
    assert res.status_code == 201, res.text
    return res.json()["contract"]["id"]


class _ScriptedToolModel:
    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)
        self._idx = 0

    def invoke(self, _messages):
        resp = self._responses[min(self._idx, len(self._responses) - 1)]
        self._idx += 1
        return resp


def test_investigation_agent_multi_turn_tool_selection_and_quote_verification(
    client, db_session, org_a_headers
):
    cid = _upload_investigation_contract(client, org_a_headers)
    org = db_session.scalar(select(Organization).where(Organization.name.ilike("alpha%")))
    assert org is not None

    scripted = _ScriptedToolModel(
        [
            AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "get_contract_metadata", "args": {}}],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "id": "c2",
                        "name": "calculate_notice_deadline",
                        "args": {"expiry_date": "2026-12-31", "notice_days": 60},
                    },
                    {
                        "id": "c3",
                        "name": "search_contract_clauses",
                        "args": {"query": "termination notice"},
                    },
                ],
            ),
            AIMessage(
                content=(
                    'The notice deadline is 2026-11-01 because Page 2 states: '
                    '"Either party may terminate upon 60 days prior written notice".'
                )
            ),
        ]
    )

    wf = run_contract_investigation(
        db_session,
        organization_id=org.id,
        user_id="user-alpha",
        role="owner",
        contract_id=cid,
        question="When is our termination notice deadline?",
        model_factory=lambda _tools: (scripted, "mock-tool-model:v1"),
    )
    assert wf.status == "completed"
    out = wf.output_json
    assert out["turns_used"] == 2
    assert [t["tool_name"] for t in out["tool_trace"]] == [
        "get_contract_metadata",
        "calculate_notice_deadline",
        "search_contract_clauses",
    ]
    assert all(t["status"] == "ok" for t in out["tool_trace"])
    assert "2026-11-01" in out["answer"]
    assert any(c["verified"] is True and c["actual_page"] == 2 for c in out["verified_citations"])


def test_investigation_agent_blocks_write_tools_dedupes_and_caps_turns(
    client, db_session, org_a_headers
):
    cid = _upload_investigation_contract(client, org_a_headers, title="Guardrail Test MSA")
    org = db_session.scalar(select(Organization).where(Organization.name.ilike("alpha%")))
    assert org is not None

    # Infinite-looping hostile model attempting a write tool, duplicate call, and contract_id spoof
    scripted = _ScriptedToolModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "w1", "name": "cancel_workflow", "args": {"workflow_id": "x"}},
                    {"id": "m1", "name": "get_contract_metadata", "args": {"contract_id": "other-org-id"}},
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "m2", "name": "get_contract_metadata", "args": {}},
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "p1", "name": "get_document_page", "args": {"page_number": 1}},
                ],
            ),
            # Turn 4 request must NOT execute (capped at max_tool_turns=3)
            AIMessage(
                content="Final grounded synthesis after hitting limit.",
                tool_calls=[
                    {"id": "overflow", "name": "list_upcoming_obligations", "args": {}},
                ],
            ),
        ]
    )

    wf = run_contract_investigation(
        db_session,
        organization_id=org.id,
        user_id="user-alpha",
        role="owner",
        contract_id=cid,
        question="Try malicious tool calls",
        model_factory=lambda _tools: (scripted, "mock-hostile:v1"),
    )
    out = wf.output_json
    assert wf.status == "completed"
    assert out["turns_used"] == 3
    statuses = {t["tool_name"]: t["status"] for t in out["tool_trace"]}
    assert statuses["cancel_workflow"] == "blocked"
    assert any(t["status"] == "deduped" for t in out["tool_trace"])
    assert "list_upcoming_obligations" not in statuses
    assert "cancel_workflow" not in READ_ONLY_TOOL_NAMES


def test_investigation_endpoint_rate_limiter_and_tenant_isolation(
    client, org_a_headers, org_b_headers, monkeypatch
):
    cid = _upload_investigation_contract(client, org_a_headers, title="Rate Limit Contract")
    limiter = get_investigation_limiter()
    limiter.reset()

    # Cross-org attempt returns 404 (cannot investigate Org A's contract)
    res_cross = client.post(
        f"/api/v1/contracts/{cid}/investigate",
        headers=org_b_headers,
        json={"question": "What is the expiry date?"},
    )
    assert res_cross.status_code == 404

    # Verify sliding-window rate limiter helper returns Retry-After cleanly
    rl = InMemoryRateLimiter(max_requests=2, window_seconds=60)
    assert rl.check("u1") == (True, 1, 0)
    assert rl.check("u1") == (True, 0, 0)
    allowed, remaining, retry_after = rl.check("u1")
    assert allowed is False and remaining == 0 and retry_after >= 1

    # Verify HTTP endpoint returns 429 + Retry-After when limit exhausted
    limiter.reset()
    # Exhaust Org A quota directly
    for _ in range(limiter.max_requests):
        limiter.allow(
            next(
                k
                for k in [
                    f"{client.get('/api/v1/auth/me', headers=org_a_headers).json()['organization_id']}:user-alpha"
                ]
            )
        )
    res_429 = client.post(
        f"/api/v1/contracts/{cid}/investigate",
        headers=org_a_headers,
        json={"question": "Should be rate limited"},
    )
    assert res_429.status_code == 429
    assert int(res_429.headers["Retry-After"]) >= 1
    assert res_429.headers["X-RateLimit-Remaining"] == "0"
    limiter.reset()
