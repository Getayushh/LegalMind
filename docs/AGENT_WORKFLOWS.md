# LegalMind 2.0 — LangGraph Agent Workflows

All workflows use typed `StateGraph` definitions (`backend/app/agents/graphs/`), bounded `recursion_limit`, persistent `PostgresSaver` checkpointing on PostgreSQL (`MemorySaver` strictly in SQLite dev/test), and chronological event logging into `workflow_events`.

## 1. `contract_review_graph`

```text
START → validate_request → load_contract → classify_contract → extract_clauses
      → retrieve_playbook → analyse_risks → verify_findings
           ├── (evidence issues & retry_count < 2) → targeted_recovery → verify_findings
           └── (else) → human_review_interrupt [PAUSE]
                              → (Approve / Reject via API) → generate_report → persist_results → END
```

- **Self-verification**: Verifies every cited quote verbatim against stored contract clauses and checks page number accuracy. Rejects fabricated LLM quotes; downgrades mismatched pages.
- **Human-in-the-Loop**: Uses LangGraph `interrupt()` and resumes via `Command(resume=...)` without re-running upstream nodes.

## 2. `contract_comparison_graph`

```text
START → validate_documents → extract_clauses → compare_changes
      → analyse_policy_impact → persist_results → END
```

Normalizes article/section headings before matching so numbering shifts are not flagged as substantive changes, then computes deterministic unified diffs and payment/amount/date/liability change categories.

## 3. `obligation_monitoring_graph`

```text
START → load_signed_contract → extract_obligations → verify_source_evidence
      → calculate_deadlines → request_approval [PAUSE] → persist_obligations → END
```

Computes notice deadlines and reminder dates strictly with deterministic Python (`timedelta`), never trusting an LLM to do calendar arithmetic. Rejected approvals create zero obligations.

## 4. `negotiation_graph`

```text
START → load_review_findings → retrieve_company_positions → select_negotiation_targets
      → draft_alternative_clauses → verify_proposals → human_approval [PAUSE] → END
```

Generates side-by-side draft replacements grounded in approved company playbook rules, exportable as a clearly watermarked DOCX redline draft without modifying the original document.
