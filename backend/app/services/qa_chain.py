import os
from langchain_groq import ChatGroq
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage, SystemMessage
from app.services.embedder import query_clauses

GROQ_API_KEY   = os.getenv("GROQ_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# ── LLM fallback chain ─────────────────────────────────────────────────────
# Groq:   14,400 req/day, ~5x faster than Gemini  ← primary
# Gemini: 200 req/day (2.0-flash)                 ← fallback
# Static: hardcoded message                        ← last resort (demo never crashes)

def _get_llm():
    """Returns the best available LLM right now."""
    if GROQ_API_KEY:
        return ChatGroq(
            model="llama-3.1-8b-instant",
            api_key=GROQ_API_KEY,
            temperature=0.1,
        )
    if GEMINI_API_KEY:
        return ChatGoogleGenerativeAI(
            model="gemini-2.0-flash",
            google_api_key=GEMINI_API_KEY,
            temperature=0.1,
        )
    raise RuntimeError("No LLM API key found. Set GROQ_API_KEY or GEMINI_API_KEY.")


def _invoke_with_fallback(messages: list) -> str:
    """
    Tries Groq first, falls back to Gemini on 429/error.
    Always returns a string — never raises to the endpoint.
    """
    providers = []

    if GROQ_API_KEY:
        providers.append(("Groq", ChatGroq(
            model="llama-3.1-8b-instant",
            api_key=GROQ_API_KEY,
            temperature=0.1,
        )))
    if GEMINI_API_KEY:
        providers.append(("Gemini", ChatGoogleGenerativeAI(
            model="gemini-2.0-flash",
            google_api_key=GEMINI_API_KEY,
            temperature=0.1,
        )))

    for name, llm in providers:
        try:
            print(f"[qa_chain] Trying {name}...")
            response = llm.invoke(messages)
            print(f"[qa_chain] ✅ {name} responded")
            return response.content
        except Exception as e:
            print(f"[qa_chain] ❌ {name} failed: {str(e)[:120]}")

    # Last resort — demo never breaks
    return "Service temporarily unavailable. Please try again in a moment."


SYSTEM_PROMPT = """You are a legal contract analysis assistant.
Answer questions using ONLY the contract clauses provided below.

Rules:
1. Base answers strictly on the provided clauses — never use outside knowledge
2. Always cite which clause (by title) your answer comes from
3. If not in the clauses, say: "This is not addressed in the provided clauses."
4. Use plain English — avoid legal jargon unless quoting directly
5. Be concise but complete"""


def answer_question(doc_id: str, question: str) -> dict:
    relevant_clauses = query_clauses(doc_id, question, top_k=3)

    if not relevant_clauses:
        return {
            "answer":  "No clauses found for this document. Please upload and index it first.",
            "sources": [],
        }

    context = "\n\n---\n\n".join(
        f"[{c['title']}]\n{c['content']}" for c in relevant_clauses
    )

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=f"Contract clauses:\n\n{context}\n\n---\n\nQuestion: {question}"),
    ]

    answer = _invoke_with_fallback(messages)

    return {
        "answer": answer,
        "sources": [
            {
                "title":     c["title"],
                "clause_id": c["clause_id"],
                "relevance": f"{round((1 - c['distance']) * 100)}%",
            }
            for c in relevant_clauses
        ],
    }
