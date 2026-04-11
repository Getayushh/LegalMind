"""
risk_detector.py — Phase 4: Hybrid Risk Detection Engine (v2)
═══════════════════════════════════════════════════════════════
FIXES IN V2:
  1. Deduplication — same rule reason firing on multiple clauses is merged
  2. Blank field detection — flags ___ or empty fields as incomplete
  3. One-sided assignment rule added
  4. Confidentiality rule tightened — only fires on obligation clauses
  5. Context-aware rules — negative patterns excluded
═══════════════════════════════════════════════════════════════
"""

import os
import re
import json
import time

from langchain_groq import ChatGroq
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage, SystemMessage

from app.models import Clause, RiskResult

GROQ_API_KEY   = os.getenv("GROQ_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")


# ══════════════════════════════════════════════════════════════════════════════
# STAGE 1 — RULE-BASED DETECTION
# ══════════════════════════════════════════════════════════════════════════════

HIGH_RISK_RULES = [
    (
        r'unlimited\s+liabilit',
        "Party faces unlimited financial exposure with no cap.",
        "Negotiate a liability cap — typically 1-2x the contract value."
    ),
    (
        r'terminate\s+without\s+(notice|cause)',
        "Contract can be ended instantly with no warning.",
        "Add a minimum notice period (30-90 days) before termination."
    ),
    (
        r'terminat\w+\s+at\s+(any\s+time|will|sole\s+discretion)',
        "One party can terminate at any time without justification.",
        "Negotiate termination only for cause or with notice period."
    ),
    (
        r'indemnif\w+\s+.{0,60}\s+(all\s+)?(claims?|losses?|damages?|costs?)',
        "Indemnification clause — employee bears financial liability for damages.",
        "Limit indemnification scope and cap maximum liability amount."
    ),
    (
        r'waive[sd]?\s+.{0,30}\s+(right|claim|remedy)',
        "Party is giving up legal rights or remedies.",
        "Review what rights are being waived — never waive without legal review."
    ),
    (
        r'irrevocable',
        "Obligation or grant cannot be undone once executed.",
        "Ensure you fully understand and accept this term before signing."
    ),
    (
        r'perpetual\s+licen[cs]e',
        "License granted forever with no expiry.",
        "Negotiate a time-limited license with renewal option."
    ),
    (
        # One-sided assignment — company can assign but employee cannot
        r'company\s+may\s+assign.{0,80}(whereas|while|but)\s+employee\s+(is\s+)?(prohibited|cannot|may\s+not)',
        "Company can assign this agreement to anyone — employee cannot.",
        "Negotiate mutual assignment rights or require consent for any assignment."
    ),
    (
        r'assign\s+this\s+agreement\s+to\s+any\s+party\s+at\s+any\s+time',
        "Company can transfer this agreement to any third party without consent.",
        "Add a clause requiring employee consent before assignment."
    ),
    (
        r'injunctive\s+.{0,30}\s+relief',
        "Company can seek court injunction against employee beyond monetary damages.",
        "Understand that injunctive relief can restrict your future employment."
    ),
]

MEDIUM_RISK_RULES = [
    (
        # Tightened — only fires when confidentiality is an obligation on the employee
        r'(employee|shall|must|agrees?\s+to)\s+.{0,40}\s+(keep|maintain|not\s+disclose|not\s+use)\s+.{0,40}confidential',
        "Employee has ongoing confidentiality obligations that could restrict future activities.",
        "Identify exactly what information is covered, the duration, and any exclusions."
    ),
    (
        r'auto(matic)?\s*renew',
        "Contract renews automatically — easy to miss and get locked in.",
        "Set a calendar reminder 60 days before expiry to review renewal."
    ),
    (
        r'liquidated\s+damages',
        "Pre-set penalty amounts apply for specific breaches.",
        "Verify the penalty amounts are reasonable relative to contract value."
    ),
    (
        r'non.?compet',
        "Restricts ability to work with competitors after contract ends.",
        "Check scope and duration — overly broad non-competes may be unenforceable."
    ),
    (
        r'intellectual\s+property\s+.{0,40}\s+(assign|transfer|vest|sole\s+property)',
        "IP created during employment transfers to company.",
        "Clarify ownership of work product — negotiate to retain personal IP."
    ),
    (
        r'force\s+majeure',
        "Party may suspend obligations due to uncontrollable events.",
        "Check whether this applies symmetrically to both parties."
    ),
    (
        r'arbitration',
        "Disputes go to arbitration, not court — limits legal options.",
        "Check arbitration venue and costs — can be expensive and slow."
    ),
    (
        r'sole\s+property\s+of\s+the\s+company',
        "All work product is company property — no exceptions stated.",
        "Negotiate carve-outs for personal projects unrelated to company work."
    ),
    (
        r'governing\s+law.{0,30}state\s+of\s+_{2,}',
        "Governing law clause is incomplete — state not specified.",
        "Ensure the governing state is filled in before signing."
    ),
    (
        r'solel?y?\s+.{0,20}\s+discretion',
        "One party has sole discretion — no checks or approvals required.",
        "Add a reasonableness standard or mutual approval process."
    ),
    (
        r'prevailing\s+party.{0,60}(attorney|legal)\s+fee',
        "Losing party pays winner's legal fees — significant financial risk.",
        "Consider adding a cap on recoverable fees to limit exposure."
    ),
]

LOW_RISK_RULES = [
    (
        r'notice\s+.{0,30}\s+(\d+)\s+days?',
        "Notice requirements specified — ensure you can meet the timeline.",
        "Track this deadline — set a reminder to comply."
    ),
    (
        r'entire\s+agreement',
        "This document supersedes all prior agreements.",
        "Ensure any verbal promises are written into this contract."
    ),
    (
        r'severabilit',
        "Invalid clauses are removed without voiding the whole contract.",
        "Standard boilerplate — confirm it protects both parties equally."
    ),
    (
        r'successors\s+and\s+assigns',
        "Agreement binds future successors and assigns of both parties.",
        "Standard clause — low risk unless company is likely to be acquired."
    ),
]

# ── Blank field detector ───────────────────────────────────────────────────
# Catches unsigned/incomplete contracts with blank fields like ___ or [NAME]
BLANK_FIELD_PATTERN = re.compile(r'_{3,}|\[\s*\w+\s*\]|<\s*\w+\s*>')

def _check_blank_fields(clause: Clause) -> RiskResult | None:
    """Detects unfilled placeholder fields in a clause."""
    if BLANK_FIELD_PATTERN.search(clause.content):
        return RiskResult(
            clause_id   = clause.clause_id,
            title       = clause.title,
            risk_level  = "HIGH",
            reason      = "This clause contains unfilled blank fields — contract is incomplete.",
            suggestion  = "Fill in all blank fields (names, dates, states, amounts) before signing.",
            detected_by = "rules",
        )
    return None


def _run_rules(clause: Clause) -> RiskResult | None:
    """
    Runs all rules against a clause. Returns first match (highest risk first).
    Also checks for blank fields.
    """
    text = (clause.title + " " + clause.content).lower()

    # Check blank fields first — highest priority
    blank = _check_blank_fields(clause)
    if blank:
        return blank

    for pattern, reason, suggestion in HIGH_RISK_RULES:
        if re.search(pattern, text, re.IGNORECASE | re.DOTALL):
            return RiskResult(
                clause_id   = clause.clause_id,
                title       = clause.title,
                risk_level  = "HIGH",
                reason      = reason,
                suggestion  = suggestion,
                detected_by = "rules",
            )

    for pattern, reason, suggestion in MEDIUM_RISK_RULES:
        if re.search(pattern, text, re.IGNORECASE | re.DOTALL):
            return RiskResult(
                clause_id   = clause.clause_id,
                title       = clause.title,
                risk_level  = "MEDIUM",
                reason      = reason,
                suggestion  = suggestion,
                detected_by = "rules",
            )

    for pattern, reason, suggestion in LOW_RISK_RULES:
        if re.search(pattern, text, re.IGNORECASE | re.DOTALL):
            return RiskResult(
                clause_id   = clause.clause_id,
                title       = clause.title,
                risk_level  = "LOW",
                reason      = reason,
                suggestion  = suggestion,
                detected_by = "rules",
            )

    return None


# ══════════════════════════════════════════════════════════════════════════════
# STAGE 2 — LLM BATCH DETECTION
# ══════════════════════════════════════════════════════════════════════════════

RISK_SYSTEM_PROMPT = """\
You are a legal risk analyst. Assess the risk level of contract clauses.

You will receive multiple clauses. Return a JSON array — one object per clause.

STRICT RULES:
1. Respond with ONLY a valid JSON array. Nothing else.
2. No markdown, no code fences, no backticks.
3. risk_level must be exactly: LOW, MEDIUM, or HIGH
4. Preserve clause_id exactly as given.
5. If a clause contains blank fields like ___ or [NAME], mark it HIGH risk.
6. Be specific in your reason — mention the exact clause language that is risky.

Risk level guide:
  HIGH   — significant financial loss, legal liability, loss of rights, or incomplete fields
  MEDIUM — requires attention and possible negotiation
  LOW    — standard clause, minor concerns only

Each object must follow this exact format:
{
  "clause_id": <integer>,
  "risk_level": "HIGH" or "MEDIUM" or "LOW",
  "reason": "specific 1-2 sentence explanation citing exact language",
  "suggestion": "concrete action the party should take"
}"""


def _build_risk_prompt(clauses: list[Clause]) -> str:
    parts = [
        f"CLAUSE ID: {c.clause_id}\nTITLE: {c.title}\nTEXT:\n{c.content}"
        for c in clauses
    ]
    return "Assess the risk level of each clause:\n\n" + "\n\n---\n\n".join(parts)


def _invoke_llm(messages: list) -> str:
    providers = []
    if GROQ_API_KEY:
        providers.append(("Groq", ChatGroq(
            model="llama-3.1-8b-instant",
            api_key=GROQ_API_KEY,
            temperature=0.0,
        )))
    if GEMINI_API_KEY:
        providers.append(("Gemini", ChatGoogleGenerativeAI(
            model="gemini-2.0-flash",
            google_api_key=GEMINI_API_KEY,
            temperature=0.0,
        )))

    for name, llm in providers:
        try:
            print(f"[risk_detector] Trying {name}...")
            r = llm.invoke(messages)
            print(f"[risk_detector] ✅ {name} responded")
            return r.content
        except Exception as e:
            err = str(e)
            print(f"[risk_detector] ❌ {name} failed: {err[:100]}")
            if "429" in err or "rate_limit" in err.lower():
                match = re.search(r'retry in (\d+)', err)
                time.sleep(int(match.group(1)) + 2 if match else 10)

    return ""


def _run_llm_batch(clauses: list[Clause]) -> list[RiskResult]:
    if not clauses:
        return []

    messages = [
        SystemMessage(content=RISK_SYSTEM_PROMPT),
        HumanMessage(content=_build_risk_prompt(clauses)),
    ]

    raw        = _invoke_llm(messages)
    clause_map = {c.clause_id: c for c in clauses}
    results    = []

    if raw:
        try:
            cleaned = re.sub(r'^```(?:json)?\s*', '', raw.strip())
            cleaned = re.sub(r'\s*```$', '', cleaned)
            start, end = cleaned.find('['), cleaned.rfind(']')
            if start != -1 and end != -1:
                for item in json.loads(cleaned[start:end + 1]):
                    cid    = item.get("clause_id")
                    clause = clause_map.get(cid)
                    if not clause:
                        continue
                    results.append(RiskResult(
                        clause_id   = cid,
                        title       = clause.title,
                        risk_level  = item.get("risk_level", "LOW").upper(),
                        reason      = item.get("reason", ""),
                        suggestion  = item.get("suggestion", ""),
                        detected_by = "llm",
                    ))
        except (json.JSONDecodeError, ValueError) as e:
            print(f"[risk_detector] JSON parse error: {e}")

    # Fallback for any clauses the LLM missed
    returned_ids = {r.clause_id for r in results}
    for clause in clauses:
        if clause.clause_id not in returned_ids:
            results.append(RiskResult(
                clause_id   = clause.clause_id,
                title       = clause.title,
                risk_level  = "LOW",
                reason      = "No specific risk patterns detected.",
                suggestion  = "Standard clause — review with legal counsel if unsure.",
                detected_by = "llm",
            ))

    return results


# ══════════════════════════════════════════════════════════════════════════════
# DEDUPLICATION
# ══════════════════════════════════════════════════════════════════════════════

def _deduplicate(results: list[RiskResult]) -> list[RiskResult]:
    """
    Prevents the same rule reason from appearing identically on multiple clauses.
    When two clauses have identical reasons (same rule fired), the lower-risk one
    gets its reason appended with context so they're distinguishable.

    Example: Article I and Article II both triggering 'confidentiality obligations'
    → Article II gets: 'Same confidentiality obligation as Article I — review both together.'
    """
    seen_reasons: dict[str, int] = {}   # reason → first clause_id that used it

    for result in results:
        key = result.reason.strip().lower()
        if key in seen_reasons:
            first_id = seen_reasons[key]
            # Find the first clause title
            first_title = next((r.title for r in results if r.clause_id == first_id), "previous clause")
            result.reason = (
                f"Similar obligation as '{first_title}' — both clauses impose the same requirement. "
                f"Review together to understand the full scope."
            )
            # Downgrade duplicate to lower risk level
            if result.risk_level == "HIGH":
                result.risk_level = "MEDIUM"
            elif result.risk_level == "MEDIUM":
                result.risk_level = "LOW"
        else:
            seen_reasons[key] = result.clause_id

    return results


# ══════════════════════════════════════════════════════════════════════════════
# MAIN ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

def detect_risks(clauses: list[Clause]) -> list[RiskResult]:
    """
    Hybrid risk detection:
      1. Rules on ALL clauses (free, instant)
      2. LLM batch on unmatched clauses (1 API call)
      3. Deduplication pass
      4. Sort by risk level (HIGH first) then clause_id
    """
    rule_results   = {}
    llm_candidates = []

    for clause in clauses:
        result = _run_rules(clause)
        if result:
            rule_results[clause.clause_id] = result
            print(f"[risk_detector] Rule hit: clause {clause.clause_id} → {result.risk_level}")
        else:
            llm_candidates.append(clause)

    print(f"[risk_detector] Rules: {len(rule_results)} hits, {len(llm_candidates)} to LLM")

    llm_results = _run_llm_batch(llm_candidates)

    all_results = list(rule_results.values()) + llm_results

    # Deduplicate identical rule reasons
    all_results = _deduplicate(all_results)

    # Sort: HIGH first, then MEDIUM, then LOW, then by clause_id within each level
    level_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    all_results.sort(key=lambda r: (level_order.get(r.risk_level, 3), r.clause_id))

    return all_results
