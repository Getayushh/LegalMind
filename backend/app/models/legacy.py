from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class Clause(BaseModel):
    clause_id: int
    title: str
    content: str
    clause_type: Optional[str] = None
    keywords: list[str] = []
    char_count: int = 0
    page_number: int = 1
    section_title: Optional[str] = None


class ClauseSummary(BaseModel):
    clause_id: int
    title: str
    summary: str
    responsibility: str
    key_point: str


class RiskResult(BaseModel):
    """Legacy Phase 4 risk result schema (preserved for backward compatibility)."""

    clause_id: int
    title: str
    risk_level: str  # LOW | MEDIUM | HIGH
    reason: str
    suggestion: str
    detected_by: str  # 'rules' | 'llm'
