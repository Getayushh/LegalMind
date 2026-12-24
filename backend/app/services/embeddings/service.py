from __future__ import annotations

import hashlib
import logging
import math
import re
import time

import httpx

from app.config.settings import Settings, get_settings
from app.core.exceptions import ExternalServiceError

logger = logging.getLogger(__name__)


def _local_hash_embedding(text: str, dimensions: int) -> list[float]:
    """
    Deterministic lightweight lexical-hash embedding strictly for offline tests
    or local dev without external embedding keys. Never mixed with real provider vectors.
    """
    vec = [0.0] * dimensions
    tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
    if not tokens:
        return vec
    for token in tokens:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


def cosine_similarity(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class EmbeddingService:
    """
    Single-model consistent embedding abstraction.
    Unlike the legacy embedder, this NEVER mixes vectors from different
    models or dimensions inside the same collection/table.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.provider = self.settings.embedding_provider
        self.model = self.settings.resolved_embedding_model
        self.dimensions = self.settings.embedding_dimensions

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        if self.provider == "local-hash":
            return [_local_hash_embedding(t, self.dimensions) for t in texts]

        if self.provider == "gemini":
            if not self.settings.gemini_api_key:
                raise ExternalServiceError(
                    "GEMINI_API_KEY is required for Gemini embeddings "
                    "(or set EMBEDDING_PROVIDER=local-hash for offline dev/testing).",
                    status_code=503,
                    code="embedding_unconfigured",
                )
            return self._embed_gemini_batch(texts)

        if self.provider == "jina":
            if not self.settings.jina_api_key:
                raise ExternalServiceError(
                    "JINA_API_KEY is required for Jina embeddings.",
                    status_code=503,
                    code="embedding_unconfigured",
                )
            return self._embed_jina_batch(texts)

        if self.provider == "huggingface":
            if not self.settings.hf_api_key:
                raise ExternalServiceError(
                    "HF_API_KEY is required for HuggingFace embeddings.",
                    status_code=503,
                    code="embedding_unconfigured",
                )
            return [self._embed_hf_single(t) for t in texts]

        raise ExternalServiceError(f"Unsupported embedding provider: {self.provider}")

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]

    def _embed_gemini_batch(self, texts: list[str]) -> list[list[float]]:
        results: list[list[float]] = []
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:batchEmbedContents?key={self.settings.gemini_api_key}"
        )
        batch_size = 32
        for i in range(0, len(texts), batch_size):
            chunk = texts[i : i + batch_size]
            payload = {
                "requests": [
                    {
                        "model": f"models/{self.model}",
                        "content": {"parts": [{"text": t[:8000]}]},
                        "outputDimensionality": self.dimensions,
                    }
                    for t in chunk
                ]
            }
            for attempt in range(3):
                try:
                    with httpx.Client(timeout=25.0) as client:
                        r = client.post(url, json=payload)
                    if r.status_code == 429 and attempt < 2:
                        time.sleep(2.0**attempt)
                        continue
                    if 400 <= r.status_code < 500 and r.status_code != 429:
                        raise ExternalServiceError(
                            f"Gemini embedding rejected (HTTP {r.status_code}): check EMBEDDING_MODEL='{self.model}'."
                        )
                    r.raise_for_status()
                    data = r.json().get("embeddings", [])
                    results.extend([item["values"] for item in data])
                    break
                except ExternalServiceError:
                    raise
                except Exception as exc:
                    if attempt == 2:
                        raise ExternalServiceError(
                            f"Gemini embedding request failed: {type(exc).__name__}"
                        ) from exc
                    time.sleep(1.5 * (attempt + 1))
        return results

    def _embed_jina_batch(self, texts: list[str]) -> list[list[float]]:
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(
                    "https://api.jina.ai/v1/embeddings",
                    headers={
                        "Authorization": f"Bearer {self.settings.jina_api_key}",
                        "Content-Type": "application/json",
                    },
                    json={"input": [t[:8000] for t in texts], "model": self.model},
                )
            r.raise_for_status()
            items = sorted(r.json()["data"], key=lambda x: x["index"])
            return [item["embedding"] for item in items]
        except Exception as exc:
            raise ExternalServiceError(f"Jina embedding failed: {type(exc).__name__}") from exc

    def _embed_hf_single(self, text: str) -> list[float]:
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(
                    f"https://api-inference.huggingface.co/pipeline/feature-extraction/{self.model}",
                    headers={"Authorization": f"Bearer {self.settings.hf_api_key}"},
                    json={"inputs": text[:4000], "options": {"wait_for_model": True}},
                )
            r.raise_for_status()
            data = r.json()
            return data[0] if isinstance(data[0], list) else data
        except Exception as exc:
            raise ExternalServiceError(f"HuggingFace embedding failed: {type(exc).__name__}") from exc


def get_embedding_service() -> EmbeddingService:
    return EmbeddingService(get_settings())
