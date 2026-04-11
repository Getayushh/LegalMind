import os
import json
import re
import time

from langchain_groq import ChatGroq
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage, SystemMessage

from app.models import Clause, ClauseSummary

GROQ_API_KEY   = os.getenv("GROQ_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# ── LLM fallback chain (same as qa_chain) ─────────────────────────────────
def _invoke_with_fallback(messages: list) -> str:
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
            print(f"[summarizer] Trying {name}...")
            response = llm.invoke(messages)
            print(f"[summarizer] ✅ {name} responded")
            return response.content
        except Exception as e:
            err = str(e)
            print(f"[summarizer] ❌ {name} failed: {err[:120]}")
            if "429" in err or "RESOURCE_EXHAUSTED" in err or "rate_limit" in err.lower():
                match = re.search(r'retry in (\d+)', err)
                wait  = int(match.group(1)) + 2 if match else 10
                print(f"[summarizer] Rate limited — waiting {wait}s before next provider...")
                time.sleep(wait)

    return ""   # triggers fallback summaries below


# ── Prompts ────────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """\
You are a legal contract analyst. Summarize contract clauses in plain English.

You will receive multiple clauses. Return a JSON array — one object per clause.

STRICT RULES:
1. Respond with ONLY a valid JSON array. Nothing else.
2. No markdown, no code fences, no backticks.
3. No preamble or explanation outside the array.
4. Preserve clause_id exactly as given.
5. If a clause contains blank fields like ___ or [NAME] or <DATE>, note it in key_point.
6. Make key_point different from summary — it should add new insight, not repeat it.

Each object must follow this exact format:
{
  "clause_id": <integer>,
  "summary": "1-2 sentence plain English explanation",
  "responsibility": "who is obligated, e.g. Both parties / Client / Provider",
  "key_point": "single most important insight — different from the summary"
}"""


def _build_batch_prompt(clauses: list[Clause]) -> str:
    parts = [
        f"CLAUSE ID: {c.clause_id}\nTITLE: {c.title}\nTYPE: {c.clause_type or 'unknown'}\nTEXT:\n{c.content}"
        for c in clauses
    ]
    return "Summarize each clause below:\n\n" + "\n\n---\n\n".join(parts)


def _extract_json_array(raw: str) -> list:
    cleaned = re.sub(r'^```(?:json)?\s*', '', raw.strip())
    cleaned = re.sub(r'\s*```$', '', cleaned)
    start   = cleaned.find('[')
    end     = cleaned.rfind(']')
    if start == -1 or end == -1:
        raise ValueError("No JSON array in response")
    return json.loads(cleaned[start:end + 1])


def summarize_all_clauses(clauses: list[Clause]) -> list[ClauseSummary]:
    """
    All clauses → 1 API call → JSON array back.
    Falls back to placeholder summaries if parsing fails.
    """
    if not clauses:
        return []

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=_build_batch_prompt(clauses)),
    ]

    raw        = _invoke_with_fallback(messages)
    clause_map = {c.clause_id: c for c in clauses}
    summaries  = []

    if raw:
        try:
            for item in _extract_json_array(raw):
                cid    = item.get("clause_id")
                clause = clause_map.get(cid)
                if clause is None:
                    continue
                summaries.append(ClauseSummary(
                    clause_id      = cid,
                    title          = clause.title,
                    summary        = item.get("summary", ""),
                    responsibility = item.get("responsibility", ""),
                    key_point      = item.get("key_point", ""),
                ))
        except (json.JSONDecodeError, ValueError) as e:
            print(f"[summarizer] JSON parse error: {e} — using fallbacks")
            raw = ""   # fall through to fallback block

    if not summaries:
        # All providers failed or parse error — return safe placeholders
        summaries = [
            ClauseSummary(
                clause_id      = c.clause_id,
                title          = c.title,
                summary        = "Summary unavailable — please retry.",
                responsibility = "Unknown",
                key_point      = "Manual review required.",
            )
            for c in clauses
        ]

    summaries.sort(key=lambda s: s.clause_id)
    return summaries
