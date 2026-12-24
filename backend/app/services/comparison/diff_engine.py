from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from app.services.extraction.dates import extract_dates_from_text, extract_payment_net_days


@dataclass
class ClauseDiff:
    change_type: str  # added | removed | modified | unchanged
    clause_title: str
    original_title: str | None
    revised_title: str | None
    original_text: str
    revised_text: str
    original_page: int | None
    revised_page: int | None
    similarity: float
    is_substantive: bool
    change_categories: list[str]
    diff_lines: list[str]


def normalize_heading(title: str) -> str:
    """Strips leading article/section numbering so numbering shifts aren't treated as substantive edits."""
    s = (title or "").strip().lower()
    s = re.sub(r"^(?:article|section)\s+[ivxlcdm0-9\.]+\s*[:\.\-)]?\s*", "", s)
    s = re.sub(r"^\d+(?:\.\d+)*[\.\)]?\s*", "", s)
    s = re.sub(r"[^a-z0-9\s]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _detect_change_categories(orig: str, rev: str) -> list[str]:
    cats: list[str] = []
    combined = f"{orig} {rev}".lower()

    orig_amounts = set(re.findall(r"(?:usd|eur|gbp|inr|\$|€|£|₹)\s?[\d,]+(?:\.\d{2})?", orig, re.I))
    rev_amounts = set(re.findall(r"(?:usd|eur|gbp|inr|\$|€|£|₹)\s?[\d,]+(?:\.\d{2})?", rev, re.I))
    if orig_amounts != rev_amounts:
        cats.append("changed_amounts")

    orig_dates = {d for _, d in extract_dates_from_text(orig)}
    rev_dates = {d for _, d in extract_dates_from_text(rev)}
    if orig_dates != rev_dates:
        cats.append("changed_dates")

    if extract_payment_net_days(orig) != extract_payment_net_days(rev):
        cats.append("changed_payment_terms")

    if "liabilit" in combined or "indemnif" in combined:
        cats.append("liability_or_indemnity")
    if "terminat" in combined or "notice" in combined:
        cats.append("termination_or_notice")
    if "renew" in combined:
        cats.append("renewal_terms")
    if any(w in combined for w in ("shall", "must", "obligat", "required to")):
        cats.append("obligations")

    return cats or ["general_wording"]


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def compare_clause_sets(
    original_clauses: list[dict],
    revised_clauses: list[dict],
) -> list[ClauseDiff]:
    """
    Matches clauses by normalized heading first, then text similarity.
    Uses deterministic difflib comparison for exact line differences.
    """
    diffs: list[ClauseDiff] = []
    matched_rev_indices: set[int] = set()

    rev_by_norm: dict[str, list[int]] = {}
    for idx, rc in enumerate(revised_clauses):
        key = normalize_heading(rc.get("section_title") or rc.get("title") or "")
        if key:
            rev_by_norm.setdefault(key, []).append(idx)

    for oc in original_clauses:
        o_title = oc.get("section_title") or oc.get("title") or "Untitled"
        o_text = oc.get("clause_text") or oc.get("content") or ""
        o_page = oc.get("page_number")
        o_norm = normalize_heading(o_title)

        best_idx: int | None = None
        best_sim = 0.0

        # 1. Exact normalized heading match
        for idx in rev_by_norm.get(o_norm, []):
            if idx not in matched_rev_indices:
                best_idx = idx
                r_text = revised_clauses[idx].get("clause_text") or revised_clauses[idx].get("content") or ""
                best_sim = difflib.SequenceMatcher(None, _normalize_whitespace(o_text), _normalize_whitespace(r_text)).ratio()
                break

        # 2. Fallback semantic/lexical similarity matching
        if best_idx is None:
            for idx, rc in enumerate(revised_clauses):
                if idx in matched_rev_indices:
                    continue
                r_text = rc.get("clause_text") or rc.get("content") or ""
                sim = difflib.SequenceMatcher(None, _normalize_whitespace(o_text), _normalize_whitespace(r_text)).ratio()
                if sim > best_sim and sim >= 0.45:
                    best_sim = sim
                    best_idx = idx

        if best_idx is None:
            diffs.append(
                ClauseDiff(
                    change_type="removed",
                    clause_title=o_title,
                    original_title=o_title,
                    revised_title=None,
                    original_text=o_text,
                    revised_text="",
                    original_page=o_page,
                    revised_page=None,
                    similarity=0.0,
                    is_substantive=True,
                    change_categories=_detect_change_categories(o_text, ""),
                    diff_lines=list(
                        difflib.unified_diff(
                            o_text.splitlines(),
                            [],
                            fromfile=f"original:{o_title}",
                            tofile="removed",
                            lineterm="",
                        )
                    ),
                )
            )
            continue

        matched_rev_indices.add(best_idx)
        rc = revised_clauses[best_idx]
        r_title = rc.get("section_title") or rc.get("title") or "Untitled"
        r_text = rc.get("clause_text") or rc.get("content") or ""
        r_page = rc.get("page_number")

        norm_o = _normalize_whitespace(o_text)
        norm_r = _normalize_whitespace(r_text)

        if norm_o == norm_r:
            diffs.append(
                ClauseDiff(
                    change_type="unchanged",
                    clause_title=o_title,
                    original_title=o_title,
                    revised_title=r_title,
                    original_text=o_text,
                    revised_text=r_text,
                    original_page=o_page,
                    revised_page=r_page,
                    similarity=1.0,
                    is_substantive=False,
                    change_categories=[],
                    diff_lines=[],
                )
            )
        else:
            diff_lines = list(
                difflib.unified_diff(
                    o_text.splitlines(),
                    r_text.splitlines(),
                    fromfile=f"original:{o_title}",
                    tofile=f"revised:{r_title}",
                    lineterm="",
                )
            )
            diffs.append(
                ClauseDiff(
                    change_type="modified",
                    clause_title=r_title,
                    original_title=o_title,
                    revised_title=r_title,
                    original_text=o_text,
                    revised_text=r_text,
                    original_page=o_page,
                    revised_page=r_page,
                    similarity=round(best_sim, 3),
                    is_substantive=True,
                    change_categories=_detect_change_categories(o_text, r_text),
                    diff_lines=diff_lines,
                )
            )

    # Added clauses
    for idx, rc in enumerate(revised_clauses):
        if idx in matched_rev_indices:
            continue
        r_title = rc.get("section_title") or rc.get("title") or "Untitled"
        r_text = rc.get("clause_text") or rc.get("content") or ""
        diffs.append(
            ClauseDiff(
                change_type="added",
                clause_title=r_title,
                original_title=None,
                revised_title=r_title,
                original_text="",
                revised_text=r_text,
                original_page=None,
                revised_page=rc.get("page_number"),
                similarity=0.0,
                is_substantive=True,
                change_categories=_detect_change_categories("", r_text),
                diff_lines=list(
                    difflib.unified_diff(
                        [],
                        r_text.splitlines(),
                        fromfile="absent",
                        tofile=f"revised:{r_title}",
                        lineterm="",
                    )
                ),
            )
        )

    return diffs
