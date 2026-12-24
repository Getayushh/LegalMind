"""LegalMind 2.0 FastAPI Entrypoint (preserves all v1 legacy endpoints + full /api/v1 platform)."""
from __future__ import annotations

import shutil
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api.v1 import api_v1_router
from app.config.settings import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.security import InMemoryRateLimiter
from app.db.session import init_db
from app.models.legacy import Clause
from app.services.chunker import chunk_into_clauses
from app.services.documents.ingestion import validate_file_upload
from app.services.embedder import add_clauses_to_db, get_all_clauses
from app.services.parser import clean_text, extract_text_from_pdf
from app.services.qa_chain import answer_question
from app.services.risk_detector import detect_risks
from app.services.summarizer import summarize_all_clauses

settings = get_settings()
configure_logging(settings.log_level)
rate_limiter = InMemoryRateLimiter(max_requests=settings.rate_limit_requests_per_minute, window_seconds=60)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure database tables exist in dev/test; Postgres production uses Alembic migrations.
    if not settings.is_postgres:
        init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="From Contract Understanding to Autonomous Contract Operations.",
    lifespan=lifespan,
)

register_exception_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Organization-Id", "X-Dev-User", "X-Scheduler-Token"],
)


@app.middleware("http")
async def request_context_and_rate_limit(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    request.state.request_id = request_id
    if request.url.path not in {"/health", "/api/v1/health"} and settings.app_env != "test":
        client_key = request.client.host if request.client else "unknown"
        if not rate_limiter.allow(client_key):
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=429,
                content={"error": {"code": "rate_limited", "message": "Too many requests. Please slow down.", "request_id": request_id}},
                headers={"X-Request-ID": request_id},
            )
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


# Register modular v1 API platform
app.include_router(api_v1_router)


# ── Legacy LegalMind v1 Endpoints (Preserved for Backward Compatibility) ──

async def _process_pdf_legacy(file: UploadFile) -> tuple[str, list[Clause]]:
    data = await file.read()
    file_type, _ = validate_file_upload(file.filename or "", data, settings.max_upload_bytes)
    if file_type != "pdf":
        raise HTTPException(status_code=400, detail="Only PDF files are accepted on this legacy endpoint.")
    doc_id = str(uuid.uuid4())
    tmp_dir = Path(tempfile.mkdtemp(prefix="lm_legacy_"))
    pdf_path = tmp_dir / f"{doc_id}.pdf"
    try:
        pdf_path.write_bytes(data)
        raw_text = extract_text_from_pdf(str(pdf_path))
        clauses = chunk_into_clauses(clean_text(raw_text))
        return doc_id, clauses
    finally:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)


@app.get("/health")
def health():
    return {"status": "ok", "version": settings.app_version, "service": "legalmind-2.0"}


@app.post("/upload")
async def upload_contract(file: UploadFile = File(...)):
    doc_id, clauses = await _process_pdf_legacy(file)
    return {"doc_id": doc_id, "clause_count": len(clauses), "clauses": [c.model_dump() for c in clauses]}


@app.post("/index")
async def index_document(file: UploadFile = File(...)):
    doc_id, clauses = await _process_pdf_legacy(file)
    stored = add_clauses_to_db(doc_id, clauses)
    return {"doc_id": doc_id, "clause_count": len(clauses), "indexed_count": stored, "status": "ready"}


class QuestionRequest(BaseModel):
    doc_id: str
    question: str


@app.post("/ask")
async def ask_question(request: QuestionRequest):
    return answer_question(request.doc_id, request.question)


@app.post("/summarize/{doc_id}")
async def summarize_document(doc_id: str):
    clauses = get_all_clauses(doc_id)
    if not clauses:
        raise HTTPException(status_code=404, detail=f"No clauses found for doc_id '{doc_id}'. Call /index first.")
    summaries = summarize_all_clauses(clauses)
    return {"doc_id": doc_id, "clause_count": len(summaries), "summaries": [s.model_dump() for s in summaries]}


@app.post("/risks/{doc_id}")
async def detect_clause_risks(doc_id: str):
    clauses = get_all_clauses(doc_id)
    if not clauses:
        raise HTTPException(status_code=404, detail=f"No clauses found for doc_id '{doc_id}'. Call /index first.")
    results = detect_risks(clauses)
    counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for r in results:
        counts[r.risk_level] = counts.get(r.risk_level, 0) + 1
    return {
        "doc_id": doc_id,
        "clause_count": len(results),
        "risk_summary": counts,
        "risks": [r.model_dump() for r in results],
    }
