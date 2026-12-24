# LegalMind 2.0 — Implementation Plan

## 1. Guiding Principles

- Preserve existing Next.js 16 + React 19 + Tailwind v4 + Firebase Auth frontend and FastAPI backend.
- Keep all legacy endpoints (`/health`, `/upload`, `/index`, `/ask`, `/summarize/{doc_id}`, `/risks/{doc_id}`) working alongside the new `/api/v1/*` surface.
- Free-tier only: Gemini (Google AI Studio) primary, Groq free tier optional fallback (explicitly gated by `ENABLE_LLM_FALLBACK=false`), Supabase Free PostgreSQL + pgvector + Storage, Render Free backend, Vercel Hobby frontend.
- Zero fake AI responses or hardcoded scores. Every LLM fallback/mock mode is strictly for tests or explicitly labeled demo mode.
- Enforce privacy warning on free-tier Gemini usage.

## 2. Database & Migrations

SQLAlchemy 2.0 models + Alembic migrations supporting PostgreSQL (with `pgvector`) in production and SQLite for isolated unit/integration tests:

1. `organizations`
2. `organization_members` (roles: `owner`, `admin`, `legal_reviewer`, `manager`, `viewer`)
3. `contracts`
4. `contract_versions`
5. `document_chunks` (with `embedding_model`, `page_number`, `section_title`, pgvector column on Postgres)
6. `clauses`
7. `policy_playbooks`
8. `policy_rules`
9. `review_findings`
10. `obligations`
11. `approval_requests`
12. `workflow_runs`
13. `workflow_events`
14. `audit_logs`
15. `email_drafts`
16. `model_usage_logs`

Plus persistent LangGraph checkpointing (`PostgresSaver` on PostgreSQL, `MemorySaver` strictly for local unit tests when `APP_ENV=test`).

## 3. Backend Module Architecture

```text
backend/app/
├── main.py                  # FastAPI entrypoint, CORS, middleware, legacy + v1 routers
├── models.py                # Legacy Pydantic schemas (preserved)
├── config/settings.py       # Pydantic Settings with load_dotenv & validation
├── core/                    # Exceptions, logging (redacted), security helpers, rate limit, RBAC
├── auth/                    # Firebase JWT verification, AuthContext, org/role dependencies
├── db/                      # SQLAlchemy engine, session, Base, Alembic migrations
├── models/                  # SQLAlchemy 2.0 ORM entities (16 tables)
├── schemas/                 # Pydantic v2 request/response schemas
├── repositories/            # Tenant-scoped data access layer
├── services/
│   ├── parser.py            # Preserved legacy wrapper
│   ├── chunker.py           # Preserved legacy wrapper
│   ├── embedder.py          # Preserved legacy wrapper
│   ├── qa_chain.py          # Upgraded to use LLM abstraction + prompt-injection guards
│   ├── risk_detector.py     # Upgraded rule engine + LLM abstraction
│   ├── summarizer.py        # Upgraded to use LLM abstraction
│   ├── documents/           # PDF/DOCX parsing with page numbers, magic-byte check, OCR fallback
│   ├── extraction/          # Structured metadata, clause extraction, deterministic date/deadline math
│   ├── llm/                 # BaseLLMProvider, GeminiProvider, GroqProvider, MockProvider, router
│   ├── embeddings/          # EmbeddingService (consistent dimensions, batching, retries)
│   ├── retrieval/           # Hybrid search (semantic + FTS/keyword, org/contract/clause filters)
│   ├── storage/             # StorageService (Supabase private bucket + signed URLs + local dev adapter)
│   ├── negotiation/         # Redline DOCX export & side-by-side diff builder
│   ├── comparison/          # Normalized clause matching & deterministic diff engine
│   └── obligations/         # Deterministic deadline engine & status sweep service
├── agents/
│   ├── states/              # TypedDict serializable LangGraph states
│   ├── prompts/             # Prompt-injection-resistant templates
│   ├── tools/               # Typed ToolRegistry with Python-enforced RBAC & audit logging
│   ├── checkpointer/        # PostgresSaver factory + cleanup utilities
│   ├── nodes/               # Specialized nodes for review, negotiation, comparison, obligations
│   └── graphs/              # contract_review_graph, negotiation_graph, contract_comparison_graph, obligation_monitoring_graph
└── api/v1/                  # Modular FastAPI routers under /api/v1
```

## 4. LangGraph Workflows

1. **`contract_review_graph`**: `validate_request → load_contract → classify_contract → extract_clauses → retrieve_playbook → analyse_risks → verify_findings ↔ targeted_recovery (max 2) → human_review_interrupt → generate_report → persist_results`
2. **`contract_comparison_graph`**: `validate_documents → parse_versions → extract_clauses → match_clauses → compare_changes → analyse_policy_impact → verify_changes → generate_comparison_report → persist_results`
3. **`obligation_monitoring_graph`**: `load_signed_contract → extract_obligations → verify_source_evidence → calculate_deadlines → create_proposed_tasks → request_approval → persist_obligations`
4. **`negotiation_graph`**: `load_review_findings → retrieve_company_positions → select_negotiation_targets → draft_alternative_clauses → verify_proposals → generate_redline → human_approval`

## 5. API Surface (`/api/v1`)

`/health`, `/auth`, `/organizations`, `/contracts`, `/reviews`, `/negotiations`, `/comparisons`, `/obligations`, `/approvals`, `/playbooks`, `/policies`, `/emails`, `/agent`, `/audit`, `/admin`

## 6. Frontend Upgrade (Next.js 16)

Preserve Next.js App Router, Firebase Auth, Tailwind v4, Recharts, Framer Motion, and dark/light enterprise styling (moving to a clean light-surface enterprise legal SaaS design with restrained indigo/violet & slate-navy accents, crisp borders, and clear hierarchy):

- Shared shell layout (`AppShell` sidebar + top bar + privacy banner + toast system)
- Typed API client (`lib/api.ts`) attaching Firebase ID tokens automatically, reading `NEXT_PUBLIC_API_URL`
- App routes:
  - `/` — Landing page (updated for LegalMind 2.0)
  - `/login`, `/signup` — Preserved Firebase auth + token sync
  - `/dashboard` — Live KPIs, risk distribution, upcoming obligations, recent workflows
  - `/contracts` — Upload PDF/DOCX, contract list, duplicate detection, search/filter
  - `/contracts/[id]` — Contract workspace (metadata, clauses, page references, review, versions, Q&A)
  - `/reviews` — Autonomous Contract Review launcher & detailed evidence-cited report
  - `/negotiation` — Side-by-side clause comparison, policy rationale, draft email, DOCX redline download
  - `/comparison` — Multi-version upload & deterministic diff viewer
  - `/obligations` — Upcoming/overdue obligations, renewals, status updates, manual check trigger
  - `/playbooks` — Company playbook & policy rule CRUD, approval status, history
  - `/agent-activity` — Live workflow execution timeline, nodes, tool calls, events, errors
  - `/approvals` — Human-in-the-loop Approval Centre (Approve/Reject + comments, resumes LangGraph)
  - `/audit` — Immutable-style audit trail viewer
  - `/settings` — Organization info, roles, LLM privacy notice, usage & system health

## 7. Dependencies to Add

- Backend: `sqlalchemy>=2.0`, `alembic>=1.14`, `psycopg[binary]>=3.2`, `pgvector>=0.3`, `langgraph-checkpoint-postgres>=2.0`, `python-docx>=1.1`, `pytest>=8.0`, `pytest-asyncio>=0.24`, `ruff>=0.8`
- Frontend: `lucide-react`

## 8. Testing & Verification Strategy

- Unit tests: PDF/DOCX extraction, page-number preservation, magic-byte validation, chunking, metadata extraction, deterministic date/deadline calculation, risk rules, evidence verifier, LLM provider retry/backoff/privacy gating, tool registry RBAC & validation, HTML sanitization.
- Workflow tests (16 required scenarios): full review, missing clauses, ambiguous dates, conflicting payment terms, empty/scanned document, invalid upload, LLM timeout, rate limit, vector failure, tool failure, interrupt, resume, rejected approval, unauthorized approval, duplicate workflow, cross-org isolation.
- Evaluation benchmark: 35 synthetic contracts (NDAs, vendor, SaaS, service, employment) with ground-truth expectations in `scripts/evaluate_agents.py` producing real measured metrics in `docs/EVALUATION.md`.
- Build & lint verification: `pytest`, `ruff check`, `npm run lint`, `npm run build`.

## 9. Deployment & CI

- `Dockerfile` (python:3.13-slim, non-root user, lightweight, no PyTorch) + `.dockerignore`
- `render.yaml` for Render Free backend
- `frontend/vercel.json` (if needed for Next.js)
- `.github/workflows/ci.yml` (pytest, ruff, frontend lint & build, basic security check)
- `.github/workflows/obligation-check.yml` (optional best-effort scheduled trigger)
- `.env.example` (complete, zero secrets)
