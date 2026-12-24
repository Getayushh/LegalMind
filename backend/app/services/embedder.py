"""Legacy ChromaDB embedder wrapper (dev-only ephemeral storage) using EmbeddingService."""
from __future__ import annotations

import logging

from app.models.legacy import Clause
from app.services.embeddings.service import get_embedding_service

logger = logging.getLogger(__name__)

_chroma_client = None


def _get_chroma_client():
    global _chroma_client
    if _chroma_client is None:
        import chromadb

        _chroma_client = chromadb.EphemeralClient()
    return _chroma_client


def get_or_create_collection(doc_id: str):
    return _get_chroma_client().get_or_create_collection(
        name=f"doc_{doc_id}",
        metadata={"hnsw:space": "cosine"},
    )


def add_clauses_to_db(doc_id: str, clauses: list[Clause]) -> int:
    if not clauses:
        return 0
    embedder = get_embedding_service()
    vectors = embedder.embed_texts([f"{c.title}\n\n{c.content}" for c in clauses])
    collection = get_or_create_collection(doc_id)
    collection.add(
        ids=[f"clause_{c.clause_id}" for c in clauses],
        documents=[c.content for c in clauses],
        embeddings=vectors,
        metadatas=[
            {
                "clause_id": c.clause_id,
                "title": c.title,
                "clause_type": c.clause_type or "general",
                "keywords": ",".join(c.keywords),
                "char_count": c.char_count,
                "page_number": c.page_number,
                "embedding_model": embedder.model,
            }
            for c in clauses
        ],
    )
    return len(clauses)


def query_clauses(doc_id: str, question: str, top_k: int = 3) -> list[dict]:
    collection = get_or_create_collection(doc_id)
    count = collection.count()
    if count == 0:
        return []
    embedder = get_embedding_service()
    question_vector = embedder.embed_query(question)
    results = collection.query(
        query_embeddings=[question_vector],
        n_results=min(top_k, count),
        include=["documents", "metadatas", "distances"],
    )
    return [
        {
            "clause_id": results["metadatas"][0][i]["clause_id"],
            "title": results["metadatas"][0][i]["title"],
            "content": results["documents"][0][i],
            "keywords": results["metadatas"][0][i]["keywords"],
            "page_number": results["metadatas"][0][i].get("page_number", 1),
            "distance": round(results["distances"][0][i], 4),
        }
        for i in range(len(results["ids"][0]))
    ]


def get_all_clauses(doc_id: str) -> list[Clause]:
    collection = get_or_create_collection(doc_id)
    if collection.count() == 0:
        return []
    results = collection.get(include=["documents", "metadatas"])
    clauses = [
        Clause(
            clause_id=results["metadatas"][i]["clause_id"],
            title=results["metadatas"][i]["title"],
            content=results["documents"][i],
            clause_type=results["metadatas"][i].get("clause_type"),
            keywords=(
                results["metadatas"][i]["keywords"].split(",")
                if results["metadatas"][i].get("keywords")
                else []
            ),
            char_count=results["metadatas"][i].get("char_count", 0),
            page_number=results["metadatas"][i].get("page_number", 1),
        )
        for i in range(len(results["ids"]))
    ]
    clauses.sort(key=lambda c: c.clause_id)
    return clauses
