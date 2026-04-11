from pydantic import BaseModel
from typing import Optional


class Clause(BaseModel):
    clause_id: int
    title: str
    content: str
    clause_type: Optional[str] = None
    keywords: list[str] = []
    char_count: int = 0


class ClauseSummary(BaseModel):
    clause_id:      int
    title:          str
    summary:        str
    responsibility: str
    key_point:      str


# ── Phase 4: Risk Detection ────────────────────────────────────────────────
class RiskResult(BaseModel):
    """
    Output for each clause from the risk detection engine.

    risk_level:  LOW / MEDIUM / HIGH
    reason:      why this risk level was assigned
    suggestion:  what the party should do about it
    detected_by: 'rules' (instant) or 'llm' (reasoned)
                 useful for debugging and transparency
    """
    clause_id:   int
    title:       str
    risk_level:  str        # LOW | MEDIUM | HIGH
    reason:      str
    suggestion:  str
    detected_by: str        # 'rules' | 'llm'
