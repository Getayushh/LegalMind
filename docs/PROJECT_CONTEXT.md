# LegalMind 2.0 — Complete Project Context, Architecture & Engineering Dossier

> **"From Contract Understanding to Autonomous Contract Operations."**  
> **Category:** Agentic AI Contract Lifecycle Management (CLM) & Legal Operations Platform  
> **Repository:** https://github.com/Getayushh/LegalMind  
> **Author:** Ayush Gupta

---

## 1. The Real-World Problem & Why LegalMind 2.0 Is Needed

### The Core Business Problem
Every startup, SMB, procurement team, finance department, and vendor management team handles agreements continuously — vendor MSAs, SaaS subscriptions, NDAs, service agreements, and employment contracts. Without a dedicated enterprise legal team (or expensive CLM platforms like Ironclad/DocuSign CLM), teams manually:

1. Read lengthy PDF/DOCX agreements page by page.
2. Hunt for buried obligations, liabilities, indemnity traps, and renewal windows.
3. Cross-check clauses against internal company policies (e.g., *"Standard payment terms must be Net 30"*, *"Unlimited liability requires legal review"*).
4. Spot missing clauses, blank placeholder fields (`___`, `[DATE]`), and conflicting terms across sections (e.g., Net 10 in Section 2 vs. Net 60 in Section 8).
5. Draft alternative negotiation wording, redlines, and vendor emails from scratch.
6. Compare revised vendor drafts against originals without confusing section renumbering for substantive edits.
7. Track post-signing deadlines — payment windows, auto-renewal opt-out dates, termination notices, SLAs, insurance renewals, and confidentiality survival periods.
8. Maintain an auditable record of *who approved what and why*.

### Why Simple Chatbots / Basic RAG Fail Here
LegalMind 1.0 (the original repository) was a **stateless PDF Q&A wrapper**:
- In-memory ephemeral ChromaDB (lost all data on restart).
- No database, no authentication, no tenant isolation, no audit trail.
- Dropped page numbers and stripped standalone numeric values during parsing.
- Silent cross-provider LLM fallback without privacy consent.
- Hardcoded outdated models (`gemini-2.0-flash`, `llama-3.1-8b-instant`) and deprecated `text-embedding-004`.
- No self-verification — LLM could hallucinate quotes or mark missed clauses `LOW` risk.
- No post-signing value (no negotiation, no version comparison, no obligation tracking).
- No human-in-the-loop governance before consequential actions.

**LegalMind 2.0** solves this by upgrading the exact same FastAPI + Next.js repository into a **persistent, multi-tenant, self-verifying, human-governed Agentic CLM platform** engineered to run 100% on free-tier infrastructure.

---

## 2. Target Users & Business Value

| User / Team | Pain Point Solved | LegalMind 2.0 Capability |
|---|---|---|
| **Startups & SMBs** | No full-time legal ops team; slow deal cycles | Automated first-pass review, policy checks, draft redlines & vendor emails |
| **Procurement** | Vendor traps (auto-renewal lock-in, unilateral termination, short payment windows) | Playbook comparison, version diffing, notice-window extraction |
| **Finance** | Conflicting payment terms, missed invoices, uncapped financial exposure | Net-day conflict detection, unlimited liability alerts, deadline feed |
| **Legal Reviewers** | Repetitive triage; lack of citations and auditability | Verbatim evidence verification, page citations, Approval Centre sign-off |
| **Contract Managers** | Missed renewals and post-signing compliance obligations | Deterministic deadline calculator, overdue sweep, completion tracking |

> **Governance Principle:** LegalMind 2.0 **never** replaces a lawyer, never claims lawyer approval, never signs agreements, and never sends external emails autonomously. Every consequential step pauses for explicit authorized human approval.

---

## 3. High-Level System Architecture

```mermaid
flowchart TD
    U["User Browser (Next.js 16 / React 19 / Tailwind v4)"]
    FB["Firebase Auth (Email/Password + Google OAuth)"]
    API["FastAPI Backend (/api/v1/* + legacy v1 endpoints)"]
    SEC["Security Layer: JWT Verify + Org Isolation + 5-Role RBAC + Rate Limit"]
    LG["LangGraph Orchestrator (4 Stateful StateGraphs)"]
    TR["Typed ToolRegistry (28 Tools, Pydantic v2, Python-Enforced RBAC)"]
    SVC["Core Services: PDF/DOCX Ingestion, Extraction, LLMRouter, EmbeddingService, Hybrid RAG"]
    HITL["Human-in-the-Loop Interrupt & Resume (Approval Centre)"]
    PG["Supabase Free PostgreSQL + pgvector (16 Tables + PostgresSaver Checkpoints)"]
    ST["Supabase Private Storage Bucket (Signed URLs)"]
    LLM["Free-Tier Models: Gemini 2.5 Flash + gemini-embedding-001 (768d) / Optional Groq qwen3.8-27b"]

    U --> FB
    U -->|"Authorization: Bearer <Firebase ID Token>"| API
    API --> SEC --> LG
    LG --> TR
    LG --> SVC
    LG <-->|"interrupt() / Command(resume)"| HITL
    SVC --> LLM
    SVC --> ST
    LG --> PG
    TR --> PG
    HITL --> PG
```

### Architectural Principles
1. **Single-backend modularity**: Upgraded existing FastAPI backend cleanly (`api/`, `auth/`, `config/`, `core/`, `db/`, `models/`, `repositories/`, `schemas/`, `services/`, `agents/`). Zero duplicate backend services.
2. **Backward compatibility**: All original v1 endpoints (`/health`, `/upload`, `/index`, `/ask`, `/summarize/{doc_id}`, `/risks/{doc_id}`) continue to work alongside `/api/v1/*`.
3. **Why a state machine (`LangGraph`) instead of multi-agent chatter?** Deterministic routing, bounded retry/recovery loops (`max 2`), strict tool caps (`max 40`), serializable checkpoints, and resumable `interrupt()` pauses without re-running upstream nodes.
4. **Serializable state separation**: Graph `TypedDict` states contain only JSON/msgpack-safe primitives. Non-serializable SQLAlchemy sessions live in `AgentRuntime` keyed by `workflow_id`.
5. **Cold-start friendly free hosting**: Zero always-on daemons or background workers. Due-obligation sweeps run deterministically on dashboard load and via a token-protected endpoint (`POST /api/v1/obligations/check-due`) callable by an optional GitHub Actions cron.

---

## 4. The 4 Stateful LangGraph Workflows

### 4.1 `contract_review_graph` (Flagship)
File: `backend/app/agents/graphs/review_graph.py`

```mermaid
flowchart LR
    S(["START"]) --> V1["validate_request"]
    V1 --> L["load_contract"]
    L --> C["classify_contract"]
    C --> E["extract_clauses"]
    E --> P["retrieve_playbook"]
    P --> R["analyse_risks"]
    R --> VF["verify_findings"]
    VF -->|"evidence issues & retries < 2"| TR["targeted_recovery"]
    TR --> VF
    VF -->|"verified / max retries"| H["human_review_interrupt (PAUSE)"]
    H -->|"Approve / Reject"| G["generate_report"]
    G --> PR["persist_results"]
    PR --> END(["END"])
```

- **Hybrid risk detection**: Deterministic explainable rules run on every clause (unlimited liability, unilateral termination, broad indemnity, waivers, perpetual licenses, auto-renewal, short payment terms `< Net 15`, blank fields, conflicting payment terms across clauses) + company playbook gap/deviation checks + **1 batched LLM call** for deeper semantic risk analysis.
- **Compulsory self-verification (`verify_findings`)**: Checks whether every quoted evidence string actually exists verbatim in the stored contract clauses and matches the cited page number. Fabricated LLM quotes are **rejected**; page mismatches are **downgraded**.
- **Bounded recovery (`targeted_recovery`)**: Attempts up to `2` re-grounding passes from source clauses — never loops infinitely.
- **Persistent HITL pause/resume**: Creates an `approval_requests` row, commits a `PostgresSaver` checkpoint, pauses via `interrupt()`, and resumes via `Command(resume=...)` across server restarts without re-running upstream nodes.

### 4.2 `contract_comparison_graph`
File: `backend/app/agents/graphs/comparison_graph.py`

`validate_documents → extract_clauses → compare_changes → analyse_policy_impact → persist_results`

- Normalizes section headings (strips `Article III:`, `Section 4.2`, `5.`) so numbering shifts are **not** flagged as substantive edits.
- Runs deterministic `difflib` comparisons and classifies change categories (`changed_amounts`, `changed_dates`, `changed_payment_terms`, `liability_or_indemnity`, `termination_or_notice`, `renewal_terms`, `obligations`).
- Uses **`0` LLM calls** (100% deterministic & zero quota cost).

### 4.3 `obligation_monitoring_graph`
File: `backend/app/agents/graphs/obligation_graph.py`

`load_signed_contract → extract_obligations → verify_source_evidence → calculate_deadlines → request_approval (PAUSE) → persist_obligations`

- Extracts payment, auto-renewal opt-out, termination notice, insurance, SLA/reporting, and confidentiality survival obligations.
- Verifies source clauses verbatim against stored contract text (`verified` vs. `needs_verification`).
- Computes notice and reminder dates using **deterministic Python `timedelta` arithmetic** (never trusting an LLM for calendar math).
- Pauses for human approval — **rejected approvals create zero obligation rows**.
- Uses **`0` LLM calls**.

### 4.4 `negotiation_graph`
File: `backend/app/agents/graphs/negotiation_graph.py`

`load_review_findings → retrieve_company_positions → select_negotiation_targets → draft_alternative_clauses → verify_proposals → human_approval (PAUSE)`

- Prioritizes `critical` / `high` / `medium` verified findings against approved playbook fallback wording.
- Drafts all replacement clauses in **1 single batched JSON LLM call** (reduced from up to 10 sequential calls — up to **90% fewer API calls**), with deterministic playbook-template fallback if the LLM is unavailable.
- Exports a watermarked **DOCX redline draft** (`python-docx`) without ever overwriting the original uploaded document.
- Creates a saved **vendor email draft** on approval (never auto-sends).

---

## 5. Document Intelligence & Hybrid RAG Pipeline

```mermaid
flowchart LR
    UP["Upload PDF / DOCX"] --> VAL["Validate Extension, Magic Bytes & Size (15 MB)"]
    VAL --> HASH["SHA-256 Deduplication (unique per org)"]
    HASH --> ST["Upload to Private Supabase Storage"]
    ST --> PARSE["PyMuPDF / python-docx (Page-Preserving) + Optional Tesseract OCR"]
    PARSE --> CHUNK["Heading-Weighted Clause Chunking (min_len=20, page_number retained)"]
    CHUNK --> META["Deterministic Metadata Extraction (null if missing, conflict & TBD flags)"]
    META --> INJ["Prompt-Injection Scan & Neutralization"]
    INJ --> EMB["Batched Embedding (gemini-embedding-001, 768d, 32 chunks/call)"]
    EMB --> DB["Store in PostgreSQL document_chunks + clauses"]
```

### Hybrid Retrieval Flow (`/api/v1/contracts/{id}/ask`)
1. Filters strictly by `organization_id` (and `contract_id` / optional `section_filter`).
2. Computes cosine similarity **only against vectors from the matching `embedding_model` and dimension** (prevents silent corruption from mixing 384d/768d/1024d vectors).
3. Combines **65% semantic cosine score + 35% lexical keyword overlap** (gracefully degrades to keyword-only if embedding service is down).
4. Wraps retrieved excerpts in `<untrusted_document>` tags so embedded text can never override system instructions.
5. Cites exact section title and page number — or explicitly replies *"I could not verify this from the uploaded contract."*

---

## 6. Typed Tool Registry (28 Tools)

File: `backend/app/agents/tools/registry.py`

Every tool enforces Pydantic v2 input validation, Python-side RBAC, call-limit caps (`AGENT_MAX_TOOL_CALLS=40`), error handling, and `workflow_events` logging. **Organization ID and User ID are always derived from the authenticated server session** — the LLM can never choose or spoof them. Zero arbitrary SQL, shell, Python execution, or unrestricted filesystem tools exist.

| Category | Tools |
|---|---|
| **Document (6)** | `get_contract_metadata`, `extract_document_text`, `search_contract_clauses`, `get_clause_by_id`, `get_document_page`, `compare_contract_versions` |
| **Policy & RAG (5)** | `get_company_playbook`, `search_policy_knowledge`, `get_policy_rule`, `compare_clause_with_policy`, `search_similar_approved_clauses` |
| **Analysis (4)** | `classify_contract_type`, `extract_structured_clauses`, `calculate_contract_risk_summary`, `verify_evidence_quote` |
| **Obligation (5)** | `calculate_notice_deadline`, `create_proposed_obligation`, `list_upcoming_obligations`, `get_overdue_obligations`, `mark_obligation_completed` |
| **Negotiation (2)** | `create_redline_draft`, `draft_vendor_email` |
| **Workflow (3)** | `request_human_approval`, `get_approval_status`, `cancel_workflow` |
| **Audit (3)** | `record_tool_execution`, `get_workflow_history`, `get_audit_events` |

---

## 7. Database Schema (16 PostgreSQL + `pgvector` Entities)

Managed by SQLAlchemy 2.0 (`backend/app/models/entities.py`) and Alembic (`backend/app/migrations/versions/0001_initial_schema.py`), plus LangGraph `PostgresSaver` tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`).

| Group | Tables | Key Features |
|---|---|---|
| **Tenancy & Auth** | `organizations`, `organization_members` | 5 roles (`owner`, `admin`, `legal_reviewer`, `manager`, `viewer`) |
| **Contracts & RAG** | `contracts`, `contract_versions`, `document_chunks`, `clauses` | Unique `(organization_id, document_hash)`, `Vector(768)` on Postgres (JSON fallback on SQLite), GIN full-text index |
| **Company Memory** | `policy_playbooks`, `policy_rules` | Versioned, org-scoped approved vs. draft rules with provenance |
| **Agents & Findings** | `workflow_runs`, `workflow_events`, `review_findings` | Persistent `thread_id`, chronological execution trace, `verified`/`downgraded`/`rejected` status |
| **Operations** | `obligations`, `approval_requests`, `email_drafts` | Deterministic dates, human sign-off records, draft-only emails |
| **Governance & Telemetry** | `audit_logs`, `model_usage_logs` | Immutable-style audit history, provider/model/token/latency tracking |

---

## 8. Security & Privacy Architecture

1. **Authentication**: Server-side Firebase ID token verification via `google.oauth2.id_token.verify_firebase_token` (no private service-account key required). `ALLOW_DEV_AUTH_BYPASS` is hard-blocked when `APP_ENV=production`.
2. **Tenant Isolation & RBAC**: Every query filters on `organization_id` derived from verified `AuthContext`. Viewers cannot upload, edit, or approve (`403`); cross-org access returns `404`.
3. **Upload Protection**: Extension allowlist (`.pdf`, `.docx`), magic-byte signature validation (`%PDF-`, ZIP `word/document.xml`), `15 MB` cap, filename sanitization, private Supabase bucket + short-lived signed URLs.
4. **Prompt-Injection Defense**: Regex scanning for override attempts + `<untrusted_document>` escaping so contracts are treated strictly as untrusted data.
5. **Privacy-Safe Model Routing**: `ENABLE_LLM_FALLBACK=false` by default — contracts are never silently sent to a second provider. Visible free-tier privacy banner warns users against uploading confidential or PII-bearing real contracts.
6. **Hardening**: Restricted CORS origins, sliding-window rate limiting, `X-Request-ID` tracing, secret-redacting log filter, HTML escaping (`escapeHtml()`) on printable reports to prevent DOM XSS.

---

## 9. Free-Tier LLM & API Call Budget

| Action | LLM Calls | Embedding Calls | Notes |
|---|---:|---:|---|
| Upload PDF / DOCX | `0` | **`1` batched** (up to 32 chunks) | Fails fast on HTTP 4xx (no wasted retries) |
| Contract Review | **`1`** | `0` | Rules, playbook & quote checks are local Python |
| Hybrid RAG Q&A | `1` | `1` | `2` calls total |
| Negotiation | **`1` batched** | `0` | Cut from up to `10` sequential calls |
| Email Draft | `1` | `0` | Saved draft only |
| Obligation Monitoring | `0` | `0` | Deterministic Python |
| Contract Comparison | `0` | `0` | Deterministic Python |

**Live Verified Free-Tier Models:**
- Primary LLM: `gemini-2.5-flash` (configured via `GEMINI_MODEL`)
- Embeddings: `gemini-embedding-001` with `outputDimensionality: 768`
- Optional Fallback LLM: `qwen/qwen3.8-27b` (Groq free developer tier)
- Infrastructure: Supabase Free (PostgreSQL + `pgvector` + private Storage), Render Free (Dockerized FastAPI), Vercel Hobby (Next.js 16), Firebase Spark (Auth)

---

## 10. Real Engineering Issues Diagnosed & Solved

These are real bugs discovered during testing and live deployment (not hypotheticals):

1. **Legacy `models.py` & Import-Time Env Bugs**: Missing `load_dotenv()`, import-time `os.getenv()` reads, temp-file leaks on PDF parse errors, wildcard CORS, DOM XSS in printable HTML reports, and spoofable cookie-only route guarding.
2. **Clause Recall Jump (`0.5547 → 0.9489`)**: The 35-contract benchmark revealed that generic `"between"` in `parties_definitions` misclassified `"1. Payment Terms\nVendor Agreement between..."`, and `MIN_CLAUSE_LENGTH=40` silently dropped short critical termination clauses. Weighting heading keywords `3×`, removing `"between"`, and lowering `min_len=20` fixed both.
3. **Deprecated Gemini Embedding Model (`404 NOT_FOUND`)**: `text-embedding-004` returned `404` on Gemini `v1beta`, causing all 17 chunks of an uploaded contract to store `embedding = NULL` after 3 wasted retries. Probed live `/v1beta/models`, migrated to `gemini-embedding-001` with explicit `outputDimensionality: 768`, added fail-fast on HTTP 4xx, and ran `scripts/migrate_embeddings.py` to backfill all `17/17` live chunks.
4. **Unavailable Groq Fallback Model**: Live `/openai/v1/models` probe showed `llama-3.3-70b-versatile` was unavailable on the Groq account; updated to verified `qwen/qwen3.8-27b`.
5. **Supabase IPv4 & `@`-in-Password Issue**: Direct DB URL (`db.<ref>.supabase.co`) is IPv6-only (`Errno 8` on IPv4) and an unencoded `@` in the password broke URL host parsing. Switched to Supabase **Session pooler** URI with URL-encoded password (`%40`).
6. **`PostgresSaver` Context Manager Checkpoint Bug (`KeyError: 'workflow_id'`)**: Wrapping `yield saver` inside `try/except Exception:` swallowed setup/runtime issues and could fall back to `MemorySaver`, wiping checkpoints on `uvicorn --reload`. Moved `yield saver` outside `try/except`, added explicit `get_tuple(config)` check before resuming, rolled back approval status on resume failure, and verified checkpoint persistence across separate DB connections (surviving restarts).
7. **Free-Tier Negotiation Quota Optimization**: Refactored `negotiation_graph` from 1 LLM call per finding (up to 10 calls) into **1 batched JSON call** (up to 90% reduction).
8. **Pytest Isolation**: Prevented `load_dotenv()` from pointing tests at live Supabase Storage by explicitly clearing `SUPABASE_URL`/`SUPABASE_SERVICE_ROLE_KEY` in `backend/tests/conftest.py`.

---

## 11. Verification & Measured Results

- **Backend unit & integration tests (`pytest -v`)**: **26 passed, 0 failed**
- **Backend lint (`ruff check app tests`)**: **All checks passed (0 errors)**
- **Frontend lint (`eslint`)**: **0 errors, 0 warnings**
- **Frontend production build (`next build --webpack`)**: **16/16 routes compiled cleanly**
- **Live Supabase verification**:
  - `alembic upgrade head` applied `0001_initial_schema` (16 tables + `pgvector` + `pg_trgm` + GIN FTS).
  - `PostgresSaver` pause/resume verified across separate connections.
  - `gemini-embedding-001 (768d)` backfilled `17/17` chunks; `gemini-2.5-flash` completed live contract review (`2627` in / `436` out tokens, `1.9s`).

### 35-Contract Synthetic Benchmark (`scripts/evaluate_agents.py`)
*Measured offline using deterministic rules + `local-hash` embeddings + `mock` LLM (zero invented scores):*

| Metric | Initial | After Fix |
|---|---:|---:|
| Classification accuracy | `100.0%` | **`100.0%`** |
| Clause extraction recall | `55.5%` | **`94.9%`** |
| Risk precision / recall | `100.0% / 100.0%` | **`100.0% / 100.0%`** (`TP=44, FP=0, FN=0`) |
| Evidence citation verification | `100.0%` | **`100.0%`** |
| Notice period extraction accuracy | `100.0%` | **`100.0%`** |
| Approval interrupt enforcement | `100.0%` | **`100.0%`** |
| Workflow completion (after approval) | `100.0%` | **`100.0%`** |

### Known Limitations
- **Free-tier privacy**: Gemini free tier may retain prompts for product improvement — synthetic contracts only.
- **Free-tier hosting**: Render Free sleeps on inactivity (cold starts ~30–60s); Supabase Free pauses after ~7 days inactive; GitHub Actions scheduled obligation checks are best-effort, not guaranteed real-time.
- **Benchmark scope**: Live LLM semantic recall on paraphrased real-world contracts has not yet been benchmarked separately from the deterministic rule suite.
- **Live cloud deploy**: Render/Vercel configs are ready (`Dockerfile`, `render.yaml`, CI workflows); live cloud deployment awaits setting env vars in Render & Vercel dashboards.

---

## 12. Repository Map

```text
LegalMind/
├── backend/
│   ├── alembic.ini
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── tests/                   # conftest.py, test_unit.py, test_workflows_and_api.py
│   └── app/
│       ├── main.py              # FastAPI app, CORS, rate limit, legacy + /api/v1
│       ├── config/settings.py   # Pydantic Settings + load_dotenv + privacy notice
│       ├── core/                # exceptions, secret-redacting logging, RBAC & security
│       ├── auth/                # Firebase JWT verification & AuthContext
│       ├── db/                  # SQLAlchemy 2.0 engine, JSONB/VectorOrJSON types
│       ├── models/              # 16 ORM entities + legacy Pydantic schemas
│       ├── migrations/          # Alembic initial schema (pgvector + pg_trgm + FTS)
│       ├── repositories/        # Audit & workflow event persistence
│       ├── schemas/             # Pydantic v2 API request/response schemas
│       ├── api/v1/              # core_routes, workflow_routes, ops_routes
│       ├── services/            # documents, extraction, llm, embeddings, retrieval,
│       │                        # storage, comparison, negotiation, obligations, contracts
│       └── agents/              # states, prompts, checkpointer, tools (28), graphs (4)
├── frontend/
│   ├── proxy.js                 # Route guard for all 11 workspace routes
│   ├── lib/                     # firebase.js, api.ts (Bearer token + escapeHtml), types.ts
│   ├── components/              # AppShell.tsx, Badges.tsx
│   └── app/                     # /, /login, /signup, /dashboard, /contracts, /contracts/[id],
│                                # /reviews, /negotiation, /comparison, /obligations,
│                                # /playbooks, /agent-activity, /approvals, /audit, /settings
├── scripts/                     # seed_demo_data.py, migrate_embeddings.py,
│                                # create_admin.py, evaluate_agents.py
├── docs/                        # ARCHITECTURE_AUDIT, IMPLEMENTATION_PLAN, ARCHITECTURE,
│                                # API, DATABASE, AGENT_WORKFLOWS, SECURITY, DEPLOYMENT,
│                                # EVALUATION, PROJECT_CONTEXT (this file)
├── .github/workflows/           # ci.yml, obligation-check.yml
├── Dockerfile
├── render.yaml
├── .env.example
├── DEMO_GUIDE.md
└── README.md
```
