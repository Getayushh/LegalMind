import chromadb
import requests
import os
from pathlib import Path
from app.models import Clause

# ── ChromaDB — in-memory (no persistence needed) ───────────────────────────
# EphemeralClient: data lives only for this server session.
# Perfect for per-user uploads — no cleanup needed, no disk usage.
chroma_client = chromadb.EphemeralClient()

# ── Embedding config ───────────────────────────────────────────────────────
JINA_API_KEY = os.getenv("JINA_API_KEY", "")
HF_API_KEY   = os.getenv("HF_API_KEY", "")


def _embed(text: str) -> list[float]:
    """
    Embedding with fallback chain:
      1. Jina v3        — 1M tokens/month free, 1024-dim, high quality
      2. HuggingFace    — 30k tokens/month free, 384-dim, reliable fallback
    """

    # ── Primary: Jina ─────────────────────────────────────────────────────
    if JINA_API_KEY:
        try:
            r = requests.post(
                "https://api.jina.ai/v1/embeddings",
                headers={
                    "Authorization": f"Bearer {JINA_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={"input": [text], "model": "jina-embeddings-v3"},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()["data"][0]["embedding"]
        except Exception as e:
            print(f"[embedder] Jina failed: {e} — trying HuggingFace...")

    # ── Fallback: HuggingFace ──────────────────────────────────────────────
    if HF_API_KEY:
        try:
            r = requests.post(
                "https://api-inference.huggingface.co/pipeline/feature-extraction"
                "/sentence-transformers/all-MiniLM-L6-v2",
                headers={"Authorization": f"Bearer {HF_API_KEY}"},
                json={"inputs": text, "options": {"wait_for_model": True}},
                timeout=20,
            )
            r.raise_for_status()
            result = r.json()
            # HF returns nested list for batches, flat list for single input
            return result[0] if isinstance(result[0], list) else result
        except Exception as e:
            print(f"[embedder] HuggingFace failed: {e}")

    raise RuntimeError(
        "All embedding providers failed. "
        "Set JINA_API_KEY and/or HF_API_KEY in your environment."
    )


# ── ChromaDB helpers ───────────────────────────────────────────────────────
def get_or_create_collection(doc_id: str):
    return chroma_client.get_or_create_collection(
        name=f"doc_{doc_id}",
        metadata={"hnsw:space": "cosine"},
    )


def add_clauses_to_db(doc_id: str, clauses: list[Clause]) -> int:
    collection = get_or_create_collection(doc_id)

    ids, documents, embeddings, metadatas = [], [], [], []

    for clause in clauses:
        vector = _embed(f"{clause.title}\n\n{clause.content}")

        ids.append(f"clause_{clause.clause_id}")
        documents.append(clause.content)
        embeddings.append(vector)
        metadatas.append({
            "clause_id":   clause.clause_id,
            "title":       clause.title,
            "clause_type": clause.clause_type,
            "keywords":    ",".join(clause.keywords),
            "char_count":  clause.char_count,
        })

    collection.add(ids=ids, documents=documents, embeddings=embeddings, metadatas=metadatas)
    return len(clauses)


def query_clauses(doc_id: str, question: str, top_k: int = 3) -> list[dict]:
    collection = get_or_create_collection(doc_id)

    count = collection.count()
    if count == 0:
        return []

    question_vector = _embed(question)

    results = collection.query(
        query_embeddings=[question_vector],
        n_results=min(top_k, count),
        include=["documents", "metadatas", "distances"],
    )

    return [
        {
            "clause_id": results["metadatas"][0][i]["clause_id"],
            "title":     results["metadatas"][0][i]["title"],
            "content":   results["documents"][0][i],
            "keywords":  results["metadatas"][0][i]["keywords"],
            "distance":  round(results["distances"][0][i], 4),
        }
        for i in range(len(results["ids"][0]))
    ]


def get_all_clauses(doc_id: str) -> list[Clause]:
    """Retrieve all stored clauses for a doc — used by /summarize and /risks."""
    collection = get_or_create_collection(doc_id)

    if collection.count() == 0:
        return []

    results = collection.get(include=["documents", "metadatas"])

    clauses = [
        Clause(
            clause_id   = results["metadatas"][i]["clause_id"],
            title       = results["metadatas"][i]["title"],
            content     = results["documents"][i],
            clause_type = results["metadatas"][i].get("clause_type"),
            keywords    = results["metadatas"][i]["keywords"].split(",") if results["metadatas"][i].get("keywords") else [],
            char_count  = results["metadatas"][i].get("char_count", 0),
        )
        for i in range(len(results["ids"]))
    ]

    clauses.sort(key=lambda c: c.clause_id)
    return clauses
