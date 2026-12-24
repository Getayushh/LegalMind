from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver

from app.config.settings import get_settings

logger = logging.getLogger(__name__)

# Single process-scoped MemorySaver for SQLite dev/test mode so pause/resume works across HTTP calls.
_DEV_MEMORY_SAVER = MemorySaver()
_SETUP_DONE: set[str] = set()


def _psycopg_conninfo(db_url: str) -> str:
    if db_url.startswith("postgresql+psycopg://"):
        return db_url.replace("postgresql+psycopg://", "postgresql://", 1)
    if db_url.startswith("postgres://"):
        return db_url.replace("postgres://", "postgresql://", 1)
    return db_url


@contextmanager
def get_checkpointer() -> Iterator[BaseCheckpointSaver]:
    """
    Yields a LangGraph checkpointer:
      - Production/PostgreSQL: persistent PostgresSaver backed by Supabase PostgreSQL
      - SQLite dev/test mode: process-scoped MemorySaver (explicitly logged)

    NOTE: Keep `yield` outside the setup `try/except` so exceptions raised by graph
    execution are NEVER swallowed or routed into a fallback MemorySaver!
    """
    settings = get_settings()
    if settings.is_postgres and settings.enable_postgres_checkpointer:
        from langgraph.checkpoint.postgres import PostgresSaver

        conninfo = _psycopg_conninfo(settings.database_url)
        cm = PostgresSaver.from_conn_string(conninfo)
        try:
            saver = cm.__enter__()
            if conninfo not in _SETUP_DONE:
                saver.setup()
                _SETUP_DONE.add(conninfo)
        except Exception as exc:
            logger.error("PostgresSaver setup failed: %s: %s", type(exc).__name__, exc)
            if settings.app_env == "production":
                raise RuntimeError(
                    "Persistent PostgreSQL checkpointer failed to initialize in production."
                ) from exc
            yield _DEV_MEMORY_SAVER
            return

        try:
            yield saver
        finally:
            cm.__exit__(None, None, None)
        return

    yield _DEV_MEMORY_SAVER


def checkpointer_mode() -> str:
    settings = get_settings()
    if settings.is_postgres and settings.enable_postgres_checkpointer:
        return "postgres"
    return "memory-dev"
