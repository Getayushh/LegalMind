from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import DocumentChunk
from app.services.embeddings.service import EmbeddingService, cosine_similarity, get_embedding_service

logger = logging.getLogger(__name__)


@dataclass
class RetrievalHit:
    chunk_id: str
    contract_id: str
    document_id: str
    page_number: int
    section_title: str
    content: str
    score: float
    semantic_score: float
    keyword_score: float


def _lexical_score(query: str, text: str) -> float:
    q_tokens = set(re.findall(r"[a-z0-9]{2,}", query.lower()))
    if not q_tokens:
        return 0.0
    t_tokens = set(re.findall(r"[a-z0-9]{2,}", text.lower()))
    if not t_tokens:
        return 0.0
    overlap = len(q_tokens & t_tokens)
    return overlap / len(q_tokens)


class HybridRetriever:
    """
    Organization-scoped hybrid retrieval combining:
      1. Semantic cosine similarity (same embedding_model only!)
      2. Lexical / keyword overlap scoring
      3. Metadata filters (organization_id, contract_id, page_number, section)
    """

    def __init__(self, embedding_service: EmbeddingService | None = None) -> None:
        self.embedding_service = embedding_service or get_embedding_service()

    def search(
        self,
        db: Session,
        *,
        organization_id: str,
        query: str,
        contract_id: str | None = None,
        section_filter: str | None = None,
        top_k: int = 5,
    ) -> list[RetrievalHit]:
        stmt = select(DocumentChunk).where(DocumentChunk.organization_id == organization_id)
        if contract_id:
            stmt = stmt.where(DocumentChunk.contract_id == contract_id)
        if section_filter:
            stmt = stmt.where(DocumentChunk.section_title.ilike(f"%{section_filter}%"))

        chunks = list(db.scalars(stmt))
        if not chunks:
            return []

        query_vec: list[float] | None = None
        try:
            query_vec = self.embedding_service.embed_query(query)
        except Exception as exc:
            logger.warning("Embedding query failed; falling back to keyword-only retrieval: %s", exc)

        expected_model = self.embedding_service.model
        hits: list[RetrievalHit] = []
        for ch in chunks:
            # Never compare vectors from mismatched models/dimensions
            sem = 0.0
            if (
                query_vec is not None
                and ch.embedding is not None
                and ch.embedding_model == expected_model
                and len(ch.embedding) == len(query_vec)
            ):
                sem = max(0.0, cosine_similarity(query_vec, ch.embedding))
            lex = _lexical_score(query, f"{ch.section_title or ''} {ch.content}")
            combined = 0.65 * sem + 0.35 * lex if query_vec is not None else lex
            hits.append(
                RetrievalHit(
                    chunk_id=ch.id,
                    contract_id=ch.contract_id,
                    document_id=ch.document_id,
                    page_number=ch.page_number,
                    section_title=ch.section_title or f"Page {ch.page_number}",
                    content=ch.content,
                    score=round(combined, 4),
                    semantic_score=round(sem, 4),
                    keyword_score=round(lex, 4),
                )
            )

        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]
