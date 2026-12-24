# LegalMind 2.0 — System Architecture

> "From Contract Understanding to Autonomous Contract Operations."

## High-Level Flow

```text
User Browser (Next.js 16 / React 19 / Firebase Auth)
        │  Authorization: Bearer <Firebase ID Token>
        ▼
FastAPI Backend (/api/v1/* + legacy v1 endpoints)
        │  RBAC + Organization Isolation + Rate Limiting + Request IDs
        ▼
LangGraph Orchestrator (4 Stateful StateGraphs)
   ├── contract_review_graph (with targeted_recovery loop + HITL interrupt)
   ├── contract_comparison_graph (normalized heading + deterministic diff)
   ├── obligation_monitoring_graph (deterministic deadlines + HITL interrupt)
   └── negotiation_graph (side-by-side drafts + DOCX redline + HITL interrupt)
        │
   Typed ToolRegistry (28 registered tools, Python-enforced RBAC)
        │
   Services: Documents (PDF/DOCX), Extraction, LLMRouter (Gemini/Groq),
             EmbeddingService, HybridRetriever, StorageService
        │
   Persistence:
   ├── Supabase Free PostgreSQL + pgvector (16 ORM tables + PostgresSaver checkpoints)
   └── Supabase Private Storage Bucket (time-limited signed URLs)
```

## Key Architectural Decisions

1. **Single-Backend Modularity**: Preserves the existing FastAPI app and Next.js 16 frontend — zero duplicate services.
2. **Serializable Agent State**: `TypedDict` state holds only JSON-safe primitives; non-serializable SQLAlchemy sessions live in `AgentRuntime` keyed by `workflow_id`.
3. **Privacy-Safe Free-Tier Routing**: `LLMRouter` never silently forwards contract content to a second provider. Cross-provider fallback requires explicit `ENABLE_LLM_FALLBACK=true`.
4. **No Local Filesystem Persistence in Production**: Production requires `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`; local adapter is strictly rejected when `APP_ENV=production`.
5. **Cold-Start Friendly**: No continuously running daemons; obligation status sweeps run deterministically on dashboard load and via a protected endpoint (`POST /api/v1/obligations/check-due`).
