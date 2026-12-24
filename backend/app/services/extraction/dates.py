from __future__ import annotations

import re
from datetime import date, timedelta

from dateutil import parser as date_parser

DATE_PATTERNS = [
    r"\b\d{4}-\d{2}-\d{2}\b",
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b",
    r"\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\b",
    r"\b\d{1,2}/\d{1,2}/\d{4}\b",
]


def parse_date_safe(text: str | None) -> date | None:
    if not text:
        return None
    cleaned = text.strip()
    if not cleaned or "___" in cleaned or "[" in cleaned:
        return None
    try:
        dt = date_parser.parse(cleaned, fuzzy=True)
        if 1990 <= dt.year <= 2100:
            return dt.date()
    except (ValueError, OverflowError, TypeError):
        return None
    return None


def extract_dates_from_text(text: str) -> list[tuple[str, date]]:
    found: list[tuple[str, date]] = []
    seen: set[date] = set()
    for pat in DATE_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            raw = m.group(0)
            parsed = parse_date_safe(raw)
            if parsed and parsed not in seen:
                seen.add(parsed)
                found.append((raw, parsed))
    return found


def calculate_notice_deadline(
    expiry_date: date,
    notice_days: int,
    reminder_lead_days: int = 14,
) -> dict[str, str]:
    """Deterministic Python deadline math for termination/renewal notice windows."""
    if notice_days < 0:
        raise ValueError("notice_days must be non-negative.")
    if reminder_lead_days < 0:
        raise ValueError("reminder_lead_days must be non-negative.")
    notice_deadline = expiry_date - timedelta(days=notice_days)
    reminder_date = notice_deadline - timedelta(days=reminder_lead_days)
    return {
        "expiry_date": expiry_date.isoformat(),
        "notice_deadline": notice_deadline.isoformat(),
        "reminder_date": reminder_date.isoformat(),
        "notice_days": str(notice_days),
    }


def classify_obligation_status(
    due_date: date | None,
    *,
    current_status: str = "upcoming",
    verification_status: str = "verified",
    today: date | None = None,
    due_soon_days: int = 14,
) -> str:
    if current_status in {"completed", "dismissed"}:
        return current_status
    if verification_status != "verified":
        return "needs_verification"
    if due_date is None:
        return "needs_verification"
    ref = today or date.today()
    if due_date < ref:
        return "overdue"
    if due_date <= ref + timedelta(days=due_soon_days):
        return "due_soon"
    return "upcoming"


def extract_notice_days(text: str) -> int | None:
    patterns = [
        r"(\d{1,3})\s*(?:\([a-zA-Z\-]+\)\s*)?days?(?:'|\s)+(?:prior\s+)?(?:written\s+)?notice",
        r"notice\s+(?:period\s+)?of\s+(?:at\s+least\s+)?(\d{1,3})\s+days?",
        r"within\s+(\d{1,3})\s+days?\s+(?:prior|before)",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            val = int(m.group(1))
            if 1 <= val <= 365:
                return val
    return None


def extract_payment_net_days(text: str) -> list[int]:
    vals: list[int] = []
    for m in re.finditer(r"\bnet\s*(\d{1,3})\b", text, re.IGNORECASE):
        vals.append(int(m.group(1)))
    for m in re.finditer(r"pay(?:able|ment)?\s+within\s+(\d{1,3})\s+days?", text, re.IGNORECASE):
        vals.append(int(m.group(1)))
    return sorted(set(v for v in vals if 1 <= v <= 365))
