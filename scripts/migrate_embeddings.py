"""
Re-embed stored DocumentChunk rows using the currently configured EMBEDDING_PROVIDER / EMBEDDING_MODEL.
Prevents mixing vectors from different models or dimensions.

Usage:
  backend/venv/bin/python scripts/migrate_embeddings.py [--dry-run]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.db.session import SessionLocal  # noqa: E402
from app.models.entities import DocumentChunk  # noqa: E402
from app.services.embeddings.service import get_embedding_service  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()

    embedder = get_embedding_service()
    db = SessionLocal()
    try:
        chunks = list(
            db.scalars(
                select(DocumentChunk).where(
                    (DocumentChunk.embedding_model.is_(None))
                    | (DocumentChunk.embedding_model != embedder.model)
                )
            )
        )
        print(f"Found {len(chunks)} chunk(s) needing re-embedding for model={embedder.model} ({embedder.dimensions}d).")
        if args.dry_run or not chunks:
            return

        for i in range(0, len(chunks), args.batch_size):
            batch = chunks[i : i + args.batch_size]
            vectors = embedder.embed_texts([f"{c.section_title or ''}\n\n{c.content}" for c in batch])
            for ch, vec in zip(batch, vectors):
                ch.embedding = vec
                ch.embedding_model = embedder.model
            db.commit()
            print(f"Re-embedded {min(i + args.batch_size, len(chunks))}/{len(chunks)}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
