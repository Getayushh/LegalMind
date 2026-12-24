# LegalMind 2.0 — Database Schema

PostgreSQL 15+ with `pgvector` and `pg_trgm` (Supabase Free recommended).  
Managed via SQLAlchemy 2.0 (`backend/app/models/entities.py`) and Alembic (`backend/app/migrations/`).

## Tables (16 Entities)

1. `organizations` — tenant root
2. `organization_members` — Firebase `user_id` ↔ `organization_id` with role (`owner`, `admin`, `legal_reviewer`, `manager`, `viewer`)
3. `contracts` — metadata, dates, `risk_level`, `status`, SHA-256 `document_hash` (unique per org), private `document_path`
4. `contract_versions` — version history for comparisons
5. `document_chunks` — page-indexed text chunks, `embedding` (`Vector(dim)` on Postgres / `JSON` on SQLite), `embedding_model`, GIN FTS index on Postgres
6. `clauses` — extracted clause records with `clause_type`, `page_number`, `section_title`, `confidence`, `is_ambiguous`
7. `policy_playbooks` — versioned company playbooks scoped by `organization_id`
8. `policy_rules` — individual approved/draft policy rules with `preferred_wording` and `severity`
9. `workflow_runs` — persistent LangGraph workflow metadata, `thread_id`, status, input/output JSON
10. `workflow_events` — chronological execution trace of nodes, tool calls, interrupts, and failures
11. `review_findings` — evidence-quoted findings with `verification_status` (`verified`, `downgraded`, `rejected`, `pending`)
12. `obligations` — tracked deadlines, reminder dates, source page/clause, verification & completion status
13. `approval_requests` — human-in-the-loop pause/resume approval items linked to `workflow_id`
14. `audit_logs` — organization-scoped record of uploads, workflow decisions, policy edits, and deletions
15. `email_drafts` — saved communication drafts (never auto-sent)
16. `model_usage_logs` — provider, model, token counts, status, latency

## Running Migrations

```bash
cd backend
alembic upgrade head
```

For re-embedding chunks after changing `EMBEDDING_PROVIDER` or `EMBEDDING_MODEL`:

```bash
backend/venv/bin/python scripts/migrate_embeddings.py --dry-run
backend/venv/bin/python scripts/migrate_embeddings.py
```
