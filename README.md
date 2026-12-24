# LegalMind 2.0

**From Contract Understanding to Autonomous Contract Operations.**

LegalMind 2.0 is an Agentic AI Contract Lifecycle Management (CLM) & Legal Operations platform built with **FastAPI**, **LangGraph**, **Supabase Free (PostgreSQL + `pgvector` + Private Storage)**, **Next.js 16**, **Tailwind CSS v4**, and **Firebase Auth**.

> **Free-Tier Privacy Warning:** Google Gemini's free tier may use submitted content to improve Google products. Do **not** upload confidential, privileged, or personally identifiable real-world contracts. Use **synthetic contracts** for demos and testing. Automated outputs do **not** constitute legal advice.

---

## Key Capabilities

- **Contract Intake & Document Intelligence**: PDF (`PyMuPDF`) & DOCX (`python-docx`) parsing with magic-byte signature validation, SHA-256 deduplication, page-number preservation, optional Tesseract OCR fallback, and private Supabase Storage with short-lived signed URLs.
- **Autonomous Contract Review (`contract_review_graph`)**: Stateful LangGraph workflow covering classification, clause extraction, company playbook retrieval, hybrid rule + LLM risk detection, compulsory verbatim evidence verification with bounded targeted recovery (`max 2` retries), and `interrupt()` human approval pause/resume backed by PostgreSQL (`PostgresSaver`).
- **Read-Only Investigation Agent (`investigation_graph`)**: Native tool-calling (`bind_tools()`) LangGraph ReAct agent inside each Contract Workspace that dynamically selects from **7 strictly read-only tools** (`get_contract_metadata`, `search_contract_clauses`, `get_document_page`, `search_policy_knowledge`, `calculate_notice_deadline`, `verify_evidence_quote`, `list_upcoming_obligations`) with a hard `max 3` turn cap, duplicate-call deduplication, post-answer verbatim quote verification, and a dedicated **sliding-window rate limiter** (`4 req/min` default, `429` + `Retry-After`).
- **Hybrid RAG Q&A**: Combines semantic vector similarity (`65%`, `gemini-embedding-001`, 768d) + lexical keyword overlap (`35%`) with `<RichAnswer />` markdown formatting, `[Page X]` citation chips, and `thinking_budget=0` for fast ~2s answers.
- **Negotiation Workspace (`negotiation_graph`)**: Side-by-side replacement drafts grounded in approved company policies (batched into **1 LLM call** for free-tier efficiency), exportable DOCX redline drafts, and a vendor email draft assistant (never auto-sends).
- **Contract Comparison (`contract_comparison_graph`)**: Normalized heading matching (ignores section numbering shifts) and deterministic diffs flagging changed amounts, dates, payment terms, liability, and termination terms.
- **Obligation Monitoring (`obligation_monitoring_graph`)**: Extracts payment, renewal, SLA, insurance, and notice deadlines with deterministic Python date arithmetic, dashboard sweeps, and an optional GitHub Actions scheduled trigger.
- **Company Playbook & Organizational Memory**: Versioned, organization-scoped policy rules strictly separated from AI-generated drafts.
- **Human-in-the-Loop Governance & Audit Trail**: Five-role RBAC (`owner`, `admin`, `legal_reviewer`, `manager`, `viewer`), persistent LangGraph checkpoints across server restarts, chronological workflow event timeline, and organization-scoped audit logs.
- **Backward Compatibility**: All original LegalMind v1 endpoints (`/health`, `/upload`, `/index`, `/ask`, `/summarize/{doc_id}`, `/risks/{doc_id}`) are preserved alongside `/api/v1/*`.

---

## Architecture Overview

```text
Next.js 16 Frontend (Firebase Auth, 16 App Router routes)
        │  Authorization: Bearer <Firebase ID Token>
        ▼
FastAPI Backend (/api/v1/* + legacy v1 endpoints)
        │  JWT verification · Org Isolation · 5-role RBAC · Rate Limiting · Secret-redacted logs
        ▼
LangGraph Orchestrator (5 StateGraphs)
   ├── contract_review_graph       (deterministic workflow + self-verifier + HITL interrupt)
   ├── negotiation_graph           (batched drafts + DOCX redline + HITL interrupt)
   ├── contract_comparison_graph   (normalized heading matching + deterministic diff)
   ├── obligation_monitoring_graph (deterministic Python deadlines + HITL interrupt)
   └── investigation_graph         (bounded read-only ReAct agent with native tool-calling)
        │
Typed ToolRegistry (28 Pydantic v2 tools — zero SQL/shell/FS tools)
        │
Supabase Free PostgreSQL + pgvector (16 ORM tables + 4 PostgresSaver checkpoint tables)
+ Supabase Private Storage Bucket (short-lived signed URLs)
```

---

## Tech Stack (100% Free-Tier Compatible)

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS v4, Recharts, Lucide Icons |
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic |
| Agent Orchestration | LangGraph (`StateGraph`, `bind_tools()`, `interrupt()` / `Command(resume=...)`, `PostgresSaver`) |
| LLM (Primary) | Google Gemini API (`gemini-2.5-flash`, `thinking_budget=0` for fast Q&A; optional `INVESTIGATE_MODEL=gemini-2.5-flash-lite`) |
| LLM (Optional Fallback) | Groq API (`qwen/qwen3.8-27b`, strictly gated behind `ENABLE_LLM_FALLBACK`) |
| Embeddings | Gemini Embeddings (`gemini-embedding-001`, `outputDimensionality: 768`) |
| Database & Storage | Supabase Free (PostgreSQL + `pgvector` + `pg_trgm` + GIN FTS + private Storage bucket) |
| Auth | Firebase Authentication (server-side RS256 ID token verification via `google-auth`) |
| Deployment | Vercel Hobby (frontend) + Render Free Docker (backend) + GitHub Actions CI |

---

## Database Schema (16 Core Entities)

Managed via SQLAlchemy 2.0 (`backend/app/models/entities.py`) and Alembic (`backend/app/migrations/versions/0001_initial_schema.py`):
- **Tenancy & Auth:** `organizations`, `organization_members`
- **Contracts & RAG:** `contracts`, `contract_versions`, `document_chunks` (`Vector(768)` + GIN FTS), `clauses`
- **Playbooks:** `policy_playbooks`, `policy_rules`
- **Agents & Oversight:** `workflow_runs`, `workflow_events`, `review_findings`, `approval_requests`
- **Operations & Telemetry:** `obligations`, `email_drafts`, `audit_logs`, `model_usage_logs`
- **LangGraph Checkpoints:** `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`

---

## API Surface (`/api/v1`)

Interactive OpenAPI docs available at `/docs`.

| Domain | Key Endpoints |
|---|---|
| Health & Auth | `GET /api/v1/health`, `GET /api/v1/auth/me`, `GET /api/v1/auth/privacy-notice` |
| Contracts & RAG | `POST/GET /api/v1/contracts/`, `GET/DELETE /api/v1/contracts/{id}`, `POST /api/v1/contracts/{id}/upload-version`, `GET /api/v1/contracts/{id}/clauses`, `POST /api/v1/contracts/{id}/ask`, **`POST /api/v1/contracts/{id}/investigate`** |
| Reviews | `POST /api/v1/reviews/`, `GET /api/v1/reviews/{wf_id}`, `GET /api/v1/reviews/{wf_id}/report`, `POST /api/v1/reviews/{wf_id}/resume`, `POST /api/v1/reviews/{wf_id}/cancel` |
| Negotiations | `POST /api/v1/negotiations/{contract_id}/generate`, `GET /api/v1/negotiations/{contract_id}/redlines`, `GET /api/v1/negotiations/{contract_id}/redline-docx` |
| Comparisons | `POST /api/v1/comparisons/`, `GET /api/v1/comparisons/{wf_id}` |
| Obligations | `POST/GET /api/v1/obligations/`, `POST /api/v1/obligations/extract/{contract_id}`, `POST /api/v1/obligations/check-due`, `PATCH /api/v1/obligations/{id}`, `POST /api/v1/obligations/{id}/complete` |
| Approvals & Playbooks | `GET /api/v1/approvals/`, `POST /api/v1/approvals/{id}/approve`, `POST /api/v1/approvals/{id}/reject`, `POST/GET/PATCH/DELETE /api/v1/playbooks/`, `POST/GET/PATCH /api/v1/policies/` |
| Emails, Agent, Audit, Admin | `POST /api/v1/emails/draft`, `GET /api/v1/emails/`, `GET /api/v1/agent/tools`, `GET /api/v1/agent/workflows`, `GET /api/v1/agent/workflows/{id}/events`, `GET /api/v1/audit/`, `GET /api/v1/admin/usage`, `GET /api/v1/admin/system-health`, `GET /api/v1/admin/dashboard-summary` |

---

## Security Highlights

- Server-side Firebase JWT verification on all `/api/v1/*` routes (`ALLOW_DEV_AUTH_BYPASS` hard-blocked in production).
- Strict `organization_id` tenant isolation derived from verified `AuthContext` — LLM cannot pass or spoof `organization_id` or `contract_id`.
- Magic-byte upload validation (`%PDF-`, ZIP `word/document.xml`), `15 MB` cap, filename sanitization, private Supabase bucket + short-lived signed URLs.
- Indirect prompt-injection neutralization (`<untrusted_document>` tags) + secret-redacting log filter + HTML-escaped report exports (`escapeHtml()`).
- Cross-provider LLM fallback defaults to `ENABLE_LLM_FALLBACK=false` so contracts are never silently sent to a second provider.

---

## Free-Tier API Call Budget

| Action | LLM Calls | Embedding Calls | Notes |
|---|---:|---:|---|
| Upload PDF / DOCX | `0` | **`1` batched call** (up to 32 chunks) | Fails fast on HTTP 4xx (no wasted retries) |
| Contract Review (`contract_review_graph`) | **`1`** | `0` | Classification, rules, playbook & quote verification run locally |
| Hybrid RAG Q&A (`/ask`) | `1` | `1` | `thinking_budget=0` for fast ~2s answers |
| Investigation Agent (`/investigate`) | **`2–4`** | `0–1` | Capped at 3 tool turns · rate-limited (`4/min` default) |
| Negotiation (`negotiation_graph`) | **`1` batched call** | `0` | Cut from up to 10 sequential calls |
| Email Draft (`/emails/draft`) | `1` | `0` | Draft saved only — never auto-sent |
| Obligation Monitoring & Comparison | `0` | `0` | 100% deterministic Python |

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
- Optional: `INVESTIGATE_RATE_LIMIT_PER_MINUTE=4`, `INVESTIGATE_MAX_TOOL_TURNS=3`, `INVESTIGATE_MODEL=gemini-2.5-flash-lite`
- Generate `SCHEDULER_SECRET_TOKEN` via `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`

Create `frontend/.env.local`:
```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_FIREBASE_API_KEY=...
NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=...
NEXT_PUBLIC_FIREBASE_PROJECT_ID=...
```

### 2. Backend (Terminal 1)
```bash
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Frontend (Terminal 2)
```bash
cd frontend
npm install
npm run dev
```

### 4. Free-Tier Cloud Deployment Summary
- **Supabase Free**: Enable `vector` & `pg_trgm` extensions in SQL Editor and create private Storage bucket `legalmind-private`.
- **Render Free**: Deploy from `render.yaml` (`Dockerfile` runs `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`). Health check: `/api/v1/health`.
- **Vercel Hobby**: Import repo with Root Directory set to `frontend`, add `NEXT_PUBLIC_*` env vars.
- **GitHub Actions**: `.github/workflows/ci.yml` runs lint, tests & build; optional `.github/workflows/obligation-check.yml` triggers daily obligation sweeps (best-effort).

*Free-tier notes:* Render sleeps after inactivity (cold starts ~30–60s), Supabase pauses after ~7 days inactive, and GitHub scheduled checks are best-effort.

### 5. Optional Scripts
```bash
backend/venv/bin/python scripts/seed_demo_data.py        # Seed synthetic demo org, playbook & 3 PDFs
cd backend && venv/bin/python ../scripts/migrate_embeddings.py  # Backfill/re-embed chunks
backend/venv/bin/python scripts/evaluate_agents.py       # 35-contract synthetic benchmark
```
See [DEMO_GUIDE.md](DEMO_GUIDE.md) for the repeatable end-to-end walkthrough.

---

## Testing & Verification

```bash
cd backend
venv/bin/pytest -v        # 29 passed (isolated SQLite + local-dev storage)
venv/bin/ruff check app tests

cd ../frontend
npm run lint              # 0 errors, 0 warnings
npm run build -- --webpack
```

### Measured Offline Benchmark (35 Synthetic Contracts)
| Metric | Score |
|---|---:|
| Classification accuracy | `100.0%` |
| Clause extraction recall | `94.9%` (up from `55.5%` after heading-weighting fix) |
| Risk precision / recall (deterministic rules) | `100.0%` / `100.0%` (`TP=44, FP=0, FN=0`) |
| Evidence citation verification rate | `100.0%` |
| Notice period extraction accuracy | `100.0%` |
| Approval interrupt enforcement rate | `100.0%` |
| Workflow completion rate (after approve) | `100.0%` |

Verified live against **Supabase PostgreSQL + `pgvector`**:
- Alembic migration `0001_initial_schema` applied (16 tables + `pgvector` + `pg_trgm` + GIN FTS).
- `PostgresSaver` checkpoint pause & resume verified across separate DB connections (survives server restarts).
- `gemini-embedding-001` (`768d`) backfilled `17/17` live chunks; `gemini-2.5-flash` contract review & Q&A verified live.

---

## Author

**Ayush Gupta** — CSE @ JIIT Noida (2027)
