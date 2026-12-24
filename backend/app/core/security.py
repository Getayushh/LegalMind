from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from pathlib import Path
from threading import Lock

# Role hierarchy and permissions
ROLE_RANK: dict[str, int] = {
    "viewer": 1,
    "manager": 2,
    "legal_reviewer": 3,
    "admin": 4,
    "owner": 5,
}

APPROVER_ROLES = {"owner", "admin", "legal_reviewer"}
EDITOR_ROLES = {"owner", "admin", "legal_reviewer", "manager"}
ADMIN_ROLES = {"owner", "admin"}


def has_role(user_role: str, allowed_roles: set[str]) -> bool:
    return user_role.lower() in allowed_roles


def sanitize_filename(filename: str) -> str:
    """Prevent path traversal and strip unsafe characters."""
    name = Path(filename or "document.pdf").name
    name = re.sub(r"[^A-Za-z0-9._\- ]+", "_", name).strip()
    return name[:180] or "document.pdf"


INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|system)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(the\s+)?(system\s+prompt|other\s+contracts|api\s+keys?|secrets?)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(a\s+)?(different|unrestricted|jailbroken)", re.IGNORECASE),
    re.compile(r"</?\s*(system|instruction|prompt|tool_call)\s*>", re.IGNORECASE),
]


def detect_prompt_injection(text: str) -> list[str]:
    """Detects suspicious instruction-like strings inside untrusted contract text."""
    hits: list[str] = []
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text):
            hits.append(pattern.pattern)
    return hits


def neutralize_untrusted_text(text: str) -> str:
    """
    Wraps and escapes untrusted document text before including it in LLM prompts.
    Prevents closing XML-like data boundaries and flags suspected injection attempts.
    """
    escaped = text.replace("</untrusted_document>", "[/untrusted_document]")
    escaped = escaped.replace("<untrusted_document>", "[untrusted_document]")
    return f"<untrusted_document>\n{escaped}\n</untrusted_document>"


def redact_pii_basic(text: str) -> tuple[str, int]:
    """
    Best-effort basic PII redaction for demo/free-tier hygiene.
    NOTE: This is NOT guaranteed anonymization.
    """
    count = 0
    patterns = [
        (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[EMAIL_REDACTED]"),
        (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN_REDACTED]"),
        (re.compile(r"\b(?:\+?\d{1,3}[\s\-]?)?(?:\(?\d{3}\)?[\s\-]?)\d{3}[\s\-]?\d{4}\b"), "[PHONE_REDACTED]"),
    ]
    out = text
    for pat, replacement in patterns:
        out, n = pat.subn(replacement, out)
        count += n
    return out, count


class InMemoryRateLimiter:
    """Lightweight sliding-window rate limiter per client key."""

    def __init__(self, max_requests: int = 60, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> tuple[bool, int, int]:
        """Returns (allowed, remaining_requests, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - q[0])) + 1)
                return False, 0, retry_after
            q.append(now)
            remaining = max(0, self.max_requests - len(q))
            return True, remaining, 0

    def allow(self, key: str) -> bool:
        allowed, _, _ = self.check(key)
        return allowed

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
