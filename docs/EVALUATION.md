# LegalMind 2.0 — Evaluation Benchmark

Benchmark script: `scripts/evaluate_agents.py`

## Methodology

- Generated **35 synthetic contracts** programmatically across 5 contract types (`nda`, `vendor_agreement`, `saas_agreement`, `service_agreement`, `employment_agreement`) with controlled ground-truth injections:
  - Unlimited liability clauses
  - Termination without notice clauses
  - Automatic renewal provisions
  - Short payment windows (`Net 10`)
  - Blank/incomplete governing law placeholders (`_________`)
  - Explicit notice windows (`30`, `45`, `60` days)
- Executed full PDF ingestion (`PyMuPDF`), metadata extraction, page-preserving chunking, deterministic rule-based risk analysis, verbatim quote verification, and the full `contract_review_graph` LangGraph workflow including `interrupt()` pause and resume.
- **Note**: Evaluation ran offline with `LLM_PROVIDER=mock` and `EMBEDDING_PROVIDER=local-hash` to measure the deterministic pipeline reproducibly without burning free-tier API quotas or inventing scores.

## Measured Results (2026-12-24)

| Metric | Initial Run | After Bug Fix | Notes |
|---|---:|---:|---|
| Corpus size | 35 | 35 | 5 contract categories |
| Contract classification accuracy | 1.0000 (100.0%) | **1.0000 (100.0%)** | Deterministic rules |
| Clause extraction recall | 0.5547 (55.5%) | **0.9489 (94.9%)** | Fixed `between` false-match & heading weighting (`3x`) + `min_len=20` |
| Risk precision | 1.0000 (100.0%) | **1.0000 (100.0%)** | TP=44, FP=0, FN=0 |
| Risk recall | 1.0000 (100.0%) | **1.0000 (100.0%)** | TP=44, FP=0, FN=0 |
| Evidence citation verification rate | 1.0000 (100.0%) | **1.0000 (100.0%)** | Exact substring verified on source page |
| Notice period extraction accuracy | 1.0000 (100.0%) | **1.0000 (100.0%)** | Deterministic regex |
| Approval interrupt enforcement rate | 1.0000 (100.0%) | **1.0000 (100.0%)** | Every run paused at `waiting_for_approval` |
| Workflow completion rate (after approve) | 1.0000 (100.0%) | **1.0000 (100.0%)** | Resumed cleanly via checkpoint |

## Limitations

Live Gemini/Groq LLM semantic risk extraction on ambiguous, paraphrased, real-world legal language has not yet been benchmarked here because no external API keys were active during this offline run.
