# LegalMind 2.0

**From Contract Understanding to Autonomous Contract Operations.**

LegalMind 2.0 is an Agentic AI Contract Lifecycle Management (CLM) & Legal Operations platform built with **FastAPI**, **LangGraph**, **Supabase Free (PostgreSQL + `pgvector` + Private Storage)**, **Next.js 16**, **Tailwind CSS v4**, and **Firebase Auth**.

> **Free-Tier Privacy Warning:** Google Gemini's free tier may use submitted content to improve Google products. Do **not** upload confidential, privileged, or personally identifiable real-world contracts. Use **synthetic contracts** for demos and testing. Automated outputs do **not** constitute legal advice.

---

## Key Capabilities

- **Contract Intake & Document Intelligence**: PDF (`PyMuPDF`) & DOCX (`python-docx`) parsing with magic-byte signature validation, SHA-256 deduplication, page-number preservation, optional Tesseract OCR fallback, and private Supabase Storage with short-lived signed URLs.
- **Autonomous Contract Review (`contract_review_graph`)**: Stateful LangGraph workflow covering classification, clause extraction, company playbook retrieval, hybrid rule + LLM risk detection, compulsory verbatim evidence verification with bounded targeted recovery (`max 2` retries), and `interrupt()` human approval pause/resume backed by PostgreSQL (`PostgresSaver`).
- **Negotiation Workspace (`negotiation_graph`)**: Side-by-side replacement drafts grounded in approved company policies (batched into **1 LLM call** for free-tier efficiency), exportable DOCX redline drafts, and a vendor email draft assistant (never auto-sends).
- **Contract Comparison (`contract_comparison_graph`)**: Normalized heading matching (ignores section numbering shifts) and deterministic diffs flagging changed amounts, dates, payment terms, liability, and termination terms.
- **Obligation Monitoring (`obligation_monitoring_graph`)**: Extracts payment, renewal, SLA, insurance, and notice deadlines with deterministic Python date arithmetic, dashboard sweeps, and an optional GitHub Actions scheduled trigger.
- **Company Playbook & Organizational Memory**: Versioned, organization-scoped policy rules strictly separated from AI-generated drafts.
- **Human-in-the-Loop Governance & Audit Trail**: Five-role RBAC (`owner`, `admin`, `legal_reviewer`, `manager`, `viewer`), persistent LangGraph checkpoints across server restarts, chronological workflow event timeline, and organization-scoped audit logs.
- **Backward Compatibility**: All original LegalMind v1 endpoints (`/health`, `/upload`, `/index`, `/ask`, `/summarize/{doc_id}`, `/risks/{doc_id}`) are preserved alongside `/api/v1/*`.

---

## Tech Stack (100% Free-Tier Compatible)

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, Recharts, Lucide Icons |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic |
| Agent Orchestration | LangGraph (`StateGraph`, `interrupt()` / `Command(resume=...)`, `PostgresSaver`) |
| LLM (Primary) | Google Gemini API (`gemini-2.5-flash`, free tier) |
| LLM (Optional Fallback) | Groq API (`qwen/qwen3.8-27b`, gated behind `ENABLE_LLM_FALLBACK`) |
| Embeddings | Gemini Embeddings (`gemini-embedding-001`, `outputDimensionality: 768`) |
| Database & Storage | Supabase Free (PostgreSQL + `pgvector` + private Storage bucket) |
| Auth | Firebase Authentication (server-side ID token verification via `google-auth`) |
| Deployment | Vercel Hobby (frontend) + Render Free Docker (backend) + GitHub Actions CI |

---

## Free-Tier API Call Budget

| Action | LLM Calls | Embedding Calls | Notes |
|---|---:|---:|---|
| Upload PDF / DOCX | `0` | **`1` batched call** (up to 32 chunks) | Fails fast on HTTP 4xx (no wasted retries) |
| Contract Review (`contract_review_graph`) | **`1`** | `0` | Classification, rules, playbook & quote verification run locally |
| Hybrid RAG Q&A (`/api/v1/contracts/{id}/ask`) | `1` | `1` | `2` calls total |
| Negotiation (`negotiation_graph`) | **`1` batched call** | `0` | Batches all targets into one JSON call |
| Email Draft (`/api/v1/emails/draft`) | `1` | `0` | Draft saved only — never auto-sent |
| Obligation Monitoring | `0` | `0` | 100% deterministic Python |
| Contract Comparison | `0` | `0` | 100% deterministic Python |

---

## Quick Start

### 1. Environment Configuration
Copy `.env.example` to `backend/.env` (or root `.env` symlinked to `backend/.env`) and fill in your free-tier keys:
- `DATABASE_URL` (use Supabase **Session pooler** URI on IPv4 networks; URL-encode `@` in password as `%40`)
- `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET=legalmind-private`
- `FIREBASE_PROJECT_ID` (matches `NEXT_PUBLIC_FIREBASE_PROJECT_ID`)
- `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-2.5-flash`
- `EMBEDDING_PROVIDER=gemini`, `EMBEDDING_MODEL=gemini-embedding-001`, `EMBEDDING_DIMENSIONS=768`
- Optional: `GROQ_API_KEY`, `GROQ_MODEL=qwen/qwen3.8-27b`, `ENABLE_LLM_FALLBACK=false`
- Generate `SCHEDULER_SECRET_TOKEN` via `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`

Create `frontend/.env.local`:
```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_FIREBASE_API_KEY=...
NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=...
NEXT_PUBLIC_FIREBASE_PROJECT_ID=...
```

> Never commit `.env` or `frontend/.env.local`. Both are gitignored.

### 2. Backend (Terminal 1)
```bash
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- API Docs: `http://127.0.0.1:8000/docs`
- Health: `http://127.0.0.1:8000/api/v1/health`

### 3. Frontend (Terminal 2)
```bash
cd frontend
npm install
npm run dev
```
- App: `http://localhost:3000`

### 4. Optional Scripts
```bash
# Seed clearly labeled SYNTHETIC demo workspace, playbook, 3 PDFs & obligations
backend/venv/bin/python scripts/seed_demo_data.py

# Backfill / re-embed document chunks when changing embedding model
cd backend && venv/bin/python ../scripts/migrate_embeddings.py

# Run 35-contract synthetic benchmark
backend/venv/bin/python scripts/evaluate_agents.py
```

---

## Testing & Verification

```bash
cd backend
venv/bin/pytest -v        # 26 passed (isolated SQLite + local-dev storage)
venv/bin/ruff check app tests

cd ../frontend
npm run lint              # 0 errors, 0 warnings
npm run build -- --webpack
```

### Measured Offline Benchmark (35 Synthetic Contracts)
| Metric | Score |
|---|---:|
| Classification accuracy | `100.0%` |
| Clause extraction recall | `94.9%` |
| Risk precision / recall (deterministic rules) | `100.0%` / `100.0%` (`TP=44, FP=0, FN=0`) |
| Evidence citation verification rate | `100.0%` |
| Notice period extraction accuracy | `100.0%` |
| Approval interrupt enforcement rate | `100.0%` |
| Workflow completion rate (after approve) | `100.0%` |

Verified live against **Supabase PostgreSQL + `pgvector`**:
- Alembic migration `0001_initial_schema` applied (16 tables + vector/trgm/FTS index).
- `PostgresSaver` checkpoint pause & resume verified across separate DB connections (survives server restarts).
- `gemini-embedding-001` (`768d`) batch embeddings and `gemini-2.5-flash` contract review verified live.

---

## Documentation

- [Architecture Audit](docs/ARCHITECTURE_AUDIT.md)
- [Implementation Plan](docs/IMPLEMENTATION_PLAN.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [API Reference](docs/API.md)
- [Database Schema](docs/DATABASE.md)
- [Agent Workflows](docs/AGENT_WORKFLOWS.md)
- [Security](docs/SECURITY.md)
- [Free-Tier Deployment Guide](docs/DEPLOYMENT.md)
- [Evaluation Benchmark](docs/EVALUATION.md)
- [Demo Guide](DEMO_GUIDE.md)

---

## Author

**Ayush Gupta** — CSE @ JIIT Noida (2027)
