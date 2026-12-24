from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path

import fitz
import pytest
from docx import Document as DocxDocument
from fastapi.testclient import TestClient

# Configure isolated test environment BEFORE importing app modules
_TEST_TMP = Path(tempfile.mkdtemp(prefix="legalmind_pytest_"))
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_TMP / 'test.db'}"
os.environ["ALLOW_DEV_AUTH_BYPASS"] = "true"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["ENABLE_LLM_FALLBACK"] = "false"
os.environ["EMBEDDING_PROVIDER"] = "local-hash"
os.environ["TEMP_UPLOAD_DIR"] = str(_TEST_TMP / "storage")
os.environ["SCHEDULER_SECRET_TOKEN"] = "test-scheduler-secret"
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = ""

from app.config.settings import get_settings  # noqa: E402
from app.db.session import SessionLocal, init_db, reset_db_cache  # noqa: E402
from app.main import app  # noqa: E402

get_settings.cache_clear()
reset_db_cache()
init_db()


def make_pdf(title: str, pages: list[str]) -> bytes:
    doc = fitz.open()
    for p_text in pages:
        page = doc.new_page()
        page.insert_text((50, 56), title, fontsize=13, fontname="helv")
        page.insert_textbox(fitz.Rect(50, 82, 545, 760), p_text, fontsize=10, fontname="helv")
    data = doc.tobytes()
    doc.close()
    return data


def make_docx(title: str, paragraphs: list[str]) -> bytes:
    doc = DocxDocument()
    doc.add_heading(title, level=1)
    for p in paragraphs:
        doc.add_paragraph(p)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def make_blank_pdf() -> bytes:
    doc = fitz.open()
    doc.new_page()
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def org_a_headers():
    return {"X-Dev-User": "user-alpha|alpha@example.com"}


@pytest.fixture()
def org_b_headers():
    return {"X-Dev-User": "user-beta|beta@example.com"}
