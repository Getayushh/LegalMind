from __future__ import annotations

from typing import Any, TypedDict


class BaseAgentState(TypedDict, total=False):
    organization_id: str
    user_id: str
    contract_id: str
    workflow_id: str
    workflow_type: str
    messages: list[dict[str, str]]
    current_step: str
    input_data: dict[str, Any]
    extracted_clauses: list[dict[str, Any]]
    retrieved_policies: list[dict[str, Any]]
    risk_findings: list[dict[str, Any]]
    verified_findings: list[dict[str, Any]]
    proposed_actions: list[dict[str, Any]]
    approval_status: str  # pending | approved | rejected | not_required
    approval_request_id: str | None
    reviewer_comment: str | None
    retry_count: int
    error_messages: list[str]
    execution_metadata: dict[str, Any]
    final_output: dict[str, Any]


class ContractReviewState(BaseAgentState, total=False):
    contract_metadata: dict[str, Any]
    classification: dict[str, Any]
    missing_clauses: list[str]
    verification_issues: list[dict[str, Any]]
    recovery_needed: bool


class ContractComparisonState(BaseAgentState, total=False):
    original_contract_id: str
    revised_contract_id: str
    original_version_doc_id: str | None
    revised_version_doc_id: str | None
    original_clauses: list[dict[str, Any]]
    revised_clauses: list[dict[str, Any]]
    clause_diffs: list[dict[str, Any]]
    policy_impacts: list[dict[str, Any]]
    verified_changes: list[dict[str, Any]]


class ObligationMonitoringState(BaseAgentState, total=False):
    contract_metadata: dict[str, Any]
    extracted_obligations: list[dict[str, Any]]
    verified_obligations: list[dict[str, Any]]
    proposed_tasks: list[dict[str, Any]]


class NegotiationState(BaseAgentState, total=False):
    negotiation_targets: list[dict[str, Any]]
    approved_positions: list[dict[str, Any]]
    alternative_proposals: list[dict[str, Any]]
    verified_proposals: list[dict[str, Any]]
    negotiation_summary: str
    email_draft: dict[str, Any]


class InvestigationState(BaseAgentState, total=False):
    question: str
    turns_used: int
    max_tool_turns: int
    conversation: list[dict[str, Any]]
    pending_tool_calls: list[dict[str, Any]]
    tool_trace: list[dict[str, Any]]
    seen_calls: list[str]
    answer: str
    verified_citations: list[dict[str, Any]]
    provider_used: str
