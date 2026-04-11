from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import shutil, uuid
from pathlib import Path
from pydantic import BaseModel

from app.services.parser       import extract_text_from_pdf, clean_text
from app.services.chunker      import chunk_into_clauses
from app.services.embedder     import add_clauses_to_db, query_clauses, get_all_clauses
from app.services.summarizer   import summarize_all_clauses
from app.services.risk_detector import detect_risks
from app.models import Clause

app = FastAPI(title="LegalMind API", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)


def _process_pdf(file: UploadFile) -> tuple[str, list[Clause]]:
    if not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")
    doc_id   = str(uuid.uuid4())
    pdf_path = UPLOAD_DIR / f"{doc_id}.pdf"
    with open(pdf_path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    raw_text = extract_text_from_pdf(str(pdf_path))
    clauses  = chunk_into_clauses(clean_text(raw_text))
    pdf_path.unlink()
    return doc_id, clauses


@app.get("/health")
def health():
    return {"status": "ok"}


# ── Phase 1 ────────────────────────────────────────────────────────────────
@app.post("/upload")
async def upload_contract(file: UploadFile = File(...)):
    doc_id, clauses = _process_pdf(file)
    return {"doc_id": doc_id, "clause_count": len(clauses), "clauses": [c.model_dump() for c in clauses]}


# ── Phase 2 ────────────────────────────────────────────────────────────────
@app.post("/index")
async def index_document(file: UploadFile = File(...)):
    doc_id, clauses = _process_pdf(file)
    stored = add_clauses_to_db(doc_id, clauses)
    return {"doc_id": doc_id, "clause_count": len(clauses), "indexed_count": stored, "status": "ready"}


class QuestionRequest(BaseModel):
    doc_id:   str
    question: str


@app.post("/ask")
async def ask_question(request: QuestionRequest):
    from app.services.qa_chain import answer_question
    return answer_question(request.doc_id, request.question)


# ── Phase 3 ────────────────────────────────────────────────────────────────
@app.post("/summarize/{doc_id}")
async def summarize_document(doc_id: str):
    clauses = get_all_clauses(doc_id)
    if not clauses:
        raise HTTPException(status_code=404, detail=f"No clauses found for doc_id '{doc_id}'. Call /index first.")
    summaries = summarize_all_clauses(clauses)
    return {"doc_id": doc_id, "clause_count": len(summaries), "summaries": [s.model_dump() for s in summaries]}


# ── Phase 4 ────────────────────────────────────────────────────────────────
@app.post("/risks/{doc_id}")
async def detect_clause_risks(doc_id: str):
    """
    Runs hybrid risk detection on every clause in an indexed document.

    Stage 1 — Rules (instant, no API call):
      Checks for high-risk patterns like unlimited liability,
      termination without notice, broad indemnification etc.

    Stage 2 — LLM batch (one API call for remaining clauses):
      Sends all clauses that rules didn't flag to Groq in one shot.

    Returns risk_level (LOW/MEDIUM/HIGH) + reason + suggestion per clause.
    Also returns a summary count so the frontend can show a risk dashboard.
    """
    clauses = get_all_clauses(doc_id)
    if not clauses:
        raise HTTPException(status_code=404, detail=f"No clauses found for doc_id '{doc_id}'. Call /index first.")

    results = detect_risks(clauses)

    # Summary counts for frontend dashboard
    counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for r in results:
        counts[r.risk_level] = counts.get(r.risk_level, 0) + 1

    return {
        "doc_id":       doc_id,
        "clause_count": len(results),
        "risk_summary": counts,
        "risks":        [r.model_dump() for r in results],
    }
