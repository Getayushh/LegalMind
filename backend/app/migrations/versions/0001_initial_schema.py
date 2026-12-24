"""Initial LegalMind 2.0 schema with pgvector support.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-24
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

import app.models.entities  # noqa: F401
from app.db.base import Base

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        op.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))

    Base.metadata.create_all(bind=bind)

    if bind.dialect.name == "postgresql":
        # Add generated full-text search index for hybrid retrieval
        op.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_document_chunks_fts "
                "ON document_chunks USING gin (to_tsvector('english', content))"
            )
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(text("DROP INDEX IF EXISTS ix_document_chunks_fts"))
    Base.metadata.drop_all(bind=bind)
