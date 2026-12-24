# LegalMind — Repository Architecture Audit

**Audit Date:** 2026-12-24  
**Repository:** `legalmind` (branch: `main`, HEAD: `c12e4bc`)  
**Target:** LegalMind 2.0 — Agentic Contract Lifecycle Management & Autonomous Legal Operations Platform

---

## 1. Existing Architecture & Technologies

The original LegalMind is a two-tier web application:

- **Frontend (`frontend/`, previously tracked as `frontend-next/`)**
  - Framework: **Next.js 16.2.3** (App Router) with **React 19.2.4** and **TypeScript 5**
  - Styling: **Tailwind CSS v4** (`@tailwindcss/postcss`), custom dark glassmorphism theme
  - Animation & Charts: `framer-motion` 12.38, `recharts` 3.8.1
  - Authentication: **Firebase JS SDK** 12.12.0 (Email/Password + Google OAuth popup)
  - Route Protection: `frontend/proxy.js` (Next.js 16 proxy convention checking a `session` cookie)
- **Backend (`backend/`)**
  - Framework: **FastAPI** 0.141.1 on Python 3.13.3 (`uvicorn` 0.54.0)
  - PDF Parsing: **PyMuPDF** (`fitz` 1.28.2)
  - Vector Store: **ChromaDB** 1.5.9 (`chromadb.EphemeralClient()` — in-memory only)
  - Embeddings: External HTTP calls to **Jina AI** (`jina-embeddings-v3`, 1024-dim) with fallback to **HuggingFace** (`all-MiniLM-L6-v2`, 384-dim)
  - LLM Orchestration: **LangChain** 1.4.3 (`langchain-groq` 1.1.3, `langchain-google-genai` 4.4.0); `langgraph` 1.2.12 is installed in the venv but unused
  - Database: **None** (no PostgreSQL, SQLite, SQLAlchemy, or Alembic)
  - Object Storage: **None** (writes uploaded PDFs to `backend/uploads/` temporarily, deletes after parse)

---

## 2. Current Folder Structure

```text
legalmind/
├── README.md
├── .gitignore
├── backend/
│   ├── requirements.txt
│   ├── uploads/
│   └── app/
│       ├── main.py                  # FastAPI app + all 6 routes (113 lines)
│       ├── models.py                # Pydantic schemas: Clause, ClauseSummary, RiskResult
│       └── services/
│           ├── parser.py            # PyMuPDF text extraction + regex cleaning
│           ├── chunker.py           # Regex clause boundary splitting + keyword tagging
│           ├── embedder.py          # Jina/HF HTTP embeddings + ChromaDB EphemeralClient
│           ├── qa_chain.py          # RAG Q&A with Groq -> Gemini fallback
│           ├── risk_detector.py     # Hybrid rule-based + LLM batch risk detection
│           └── summarizer.py        # LLM batch clause summarization
└── frontend/
    ├── package.json
    ├── proxy.js                     # Cookie-based route guard for /dashboard
    ├── lib/firebase.js              # Firebase client init
    ├── context/AuthContext.tsx      # Auth state provider
    └── app/
        ├── layout.tsx
        ├── globals.css
        ├── page.tsx                 # Landing page
        ├── login/page.tsx           # Firebase email/Google login
        ├── signup/page.tsx          # Firebase email/Google signup
        └── dashboard/page.tsx       # Monolithic 768-line dashboard UI
```

**Git Working Tree Note:** `frontend-next` is marked deleted and replaced by untracked `frontend/`. No `.env` is committed. `frontend/.env.local` exists locally (not inspected/committed).

---

## 3. Existing APIs

| Method | Path | Function | Status |
|---|---|---|---|
| `GET` | `/health` | Returns `{"status": "ok"}` | Working (minimal) |
| `POST` | `/upload` | Parses PDF and returns clauses (no storage/indexing) | Working |
| `POST` | `/index` | Parses PDF, embeds, stores in ephemeral ChromaDB | Partially working (requires `JINA_API_KEY`/`HF_API_KEY`, ephemeral) |
| `POST` | `/ask` | Semantic Q&A over ChromaDB + Groq/Gemini | Partially working (no auth, no page cites, ephemeral) |
| `POST` | `/summarize/{doc_id}` | Batch LLM summarization of indexed clauses | Partially working (silently returns placeholder on error) |
| `POST` | `/risks/{doc_id}` | Hybrid rule-based + LLM risk detection | Partially working (silently marks missed clauses LOW) |

---

## 4. Existing Data Models

Pydantic-only (no database tables):
- `Clause`: `clause_id`, `title`, `content`, `clause_type`, `keywords`, `char_count`
- `ClauseSummary`: `clause_id`, `title`, `summary`, `responsibility`, `key_point`
- `RiskResult`: `clause_id`, `title`, `risk_level`, `reason`, `suggestion`, `detected_by`

---

## 5. Feature Audit

| Feature | Status | Notes |
|---|---|---|
| PDF upload | Partially working | Extension check only (`.endswith(".pdf")`); no MIME/magic check, no size limit, no `try/finally` cleanup |
| PyMuPDF parsing | Partially working | Loses page numbers by joining all pages with `\n`; regex strips standalone digits which can erase numeric values/section numbers |
| Text chunking | Partially working | Regex boundary detection works on standard headers; drops page numbers and section hierarchy |
| Embedding generation | Broken without paid/external keys | Reads env vars at import time; mixes 1024-dim Jina and 384-dim HF vectors in the same fallback chain; no retry/batching |
| ChromaDB storage | Ephemeral only | `EphemeralClient()` loses all vectors on restart; no org/tenant scoping |
| Contract Q&A | Partially working | No auth, no page citation, no prompt-injection defense, no hybrid keyword search |
| Hybrid risk detection | Partially working | Good baseline rules, but duplicates risk-reason strings across clauses by downgrading severity; LLM missed clauses silently default to `LOW` |
| Gemini/Groq routing | Flawed | Hardcodes `llama-3.1-8b-instant` & `gemini-2.0-flash`; reads env at import time; auto-fallbacks across providers without user consent |
| Firebase auth (frontend) | Working | Email/password & Google popup; never sends ID token to backend |
| Firebase auth (backend) | Missing | Backend has zero authentication or authorization |
| Dashboard | Partially working | Rich visual shell, but 768-line monolith, hardcoded `http://localhost:8000`, session-only state, no backend persistence |

---

## 6. Technical Debt & Code Issues

1. **Missing `load_dotenv()`** — `backend/app/main.py` never calls `python-dotenv`, so `.env` files are ignored unless exported externally.
2. **Import-time env reads** — `embedder.py`, `qa_chain.py`, `risk_detector.py`, `summarizer.py` capture `os.getenv(...)` at module import time.
3. **Duplicated LLM code** — `_invoke_with_fallback` / `_invoke_llm` is copy-pasted across three files with inconsistent retry behavior.
4. **Vector dimension mismatch risk** — `embedder.py` falls back from Jina (1024-dim) to HuggingFace (384-dim) inside the same ChromaDB collection, which corrupts/breaks retrieval if the primary fails mid-lifecycle.
5. **No `try/finally` on temp upload cleanup** — exceptions during PDF parsing leak files in `backend/uploads/`.
6. **Hardcoded API URL** — `frontend/app/dashboard/page.tsx` hardcodes `const API = "http://localhost:8000"`.
7. **Monolithic frontend page** — `dashboard/page.tsx` combines layout, upload, charts, PDF export, settings, and navigation in 768 lines.
8. **Outdated model names** — `gemini-2.0-flash` and `llama-3.1-8b-instant` are hardcoded across services instead of being env-configurable.
9. **Missing tests, CI, Docker, migrations, and deployment configs**.
10. **Docs mismatch** — `README.md` references `frontend-next/` and `Groq → Gemini` routing without privacy warnings.

---

## 7. Security Vulnerabilities Identified

| Severity | Finding | Location |
|---|---|---|
| **Critical** | Zero backend authentication/authorization — all endpoints are open to anonymous internet callers | `backend/app/main.py` |
| **Critical** | No tenant/organization isolation — anyone knowing a `doc_id` can read/query/analyze any contract | `backend/app/main.py`, `embedder.py` |
| **High** | Wildcard CORS (`allow_origins=["*"]`) | `backend/app/main.py` |
| **High** | DOM XSS in `printSummaryPDF()` — interpolates unescaped `doc.name`, `r.title`, `r.reason`, `s.summary` directly into `w.document.write(html)` | `frontend/app/dashboard/page.tsx` |
| **High** | Spoofable frontend cookie guard — `document.cookie = "session=true"` grants access to `/dashboard` without verifying a Firebase token | `frontend/login/page.tsx`, `frontend/proxy.js` |
| **High** | Automatic cross-provider LLM fallback sends confidential contract text to a second provider without explicit opt-in | `qa_chain.py`, `risk_detector.py`, `summarizer.py` |
| **Medium** | No file magic-byte validation, no file size cap, unsanitized filename handling | `backend/app/main.py` |
| **Medium** | No prompt-injection defenses — untrusted contract text is concatenated directly with instructions | `qa_chain.py`, `risk_detector.py`, `summarizer.py` |
| **Medium** | Case-sensitive extension check (`.endswith(".pdf")` rejects `.PDF`) and no DOCX support | `backend/app/main.py` |

---

## 8. Required Migrations

1. **Vector Storage**: Keep optional ChromaDB only for legacy dev compatibility; add PostgreSQL + `pgvector` (`document_chunks` table) with explicit `embedding_model` and dimension tracking + `scripts/migrate_embeddings.py`.
2. **Persistence**: Introduce SQLAlchemy 2.0 + Alembic with 16 normalized PostgreSQL tables (and SQLite test compatibility so CI runs offline with zero external DB credentials).
3. **Object Storage**: Replace local `uploads/` persistence with `StorageService` (Supabase private bucket via REST API with signed URLs, plus clean temp processing directory deletion).
4. **Authentication**: Verify Firebase ID tokens server-side via `google-auth` (`verify_firebase_token`) on all protected routes; preserve Firebase JS SDK on frontend and attach `Authorization: Bearer <idToken>` on every API request.
5. **Frontend Architecture**: Preserve Next.js 16 App Router + React 19 + Tailwind v4 + Firebase auth; refactor into clean modular pages, shared API client, layout shell, and dedicated workspaces for all LegalMind 2.0 modules.
