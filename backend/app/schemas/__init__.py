"""Pydantic v2 API request/response schemas."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ReviewStartRequest(BaseModel):
    contract_id: str
    scope: str = "full"
    prevent_duplicate: bool = True


class WorkflowDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    comment: str = ""


class ApprovalActionRequest(BaseModel):
    comment: str = ""


class ComparisonStartRequest(BaseModel):
    original_contract_id: str
    revised_contract_id: str
    original_version_doc_id: Optional[str] = None
    revised_version_doc_id: Optional[str] = None


class ObligationCreateRequest(BaseModel):
    contract_id: str
    title: str
    description: str = ""
    category: str = "general"
    responsible_party: Optional[str] = None
    due_date: Optional[str] = None
    reminder_date: Optional[str] = None
    recurrence: Optional[str] = None
    priority: str = "medium"
    source_clause: Optional[str] = None
    source_page: Optional[int] = None


class ObligationUpdateRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    due_date: Optional[str] = None
    reminder_date: Optional[str] = None
    responsible_party: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    verification_status: Optional[str] = None


class PlaybookCreateRequest(BaseModel):
    title: str
    description: Optional[str] = None
    contract_type: str = "all"
    status: str = "approved"


class PlaybookUpdateRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    contract_type: Optional[str] = None
    status: Optional[str] = None


class PolicyRuleCreateRequest(BaseModel):
    playbook_id: str
    rule_name: str
    rule_description: str
    expected_condition: str
    clause_type: str = "general"
    severity: str = "high"
    preferred_wording: Optional[str] = None
    status: str = "approved"


class PolicyRuleUpdateRequest(BaseModel):
    rule_name: Optional[str] = None
    rule_description: Optional[str] = None
    expected_condition: Optional[str] = None
    clause_type: Optional[str] = None
    severity: Optional[str] = None
    preferred_wording: Optional[str] = None
    status: Optional[str] = None


class EmailDraftRequest(BaseModel):
    contract_id: str
    tone: str = "professional"
    recipients: list[str] = Field(default_factory=list)
    instructions: str = ""


class ContractAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1500)
    top_k: int = Field(default=5, ge=1, le=15)


class AgentRunRequest(BaseModel):
    workflow_type: str
    contract_id: Optional[str] = None
    input_data: dict[str, Any] = Field(default_factory=dict)


class MemberRoleUpdateRequest(BaseModel):
    user_id: str
    email: Optional[str] = None
    role: str = Field(pattern="^(owner|admin|legal_reviewer|manager|viewer)$")
