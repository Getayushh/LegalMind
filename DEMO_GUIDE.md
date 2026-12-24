# LegalMind 2.0 — Repeatable Demo Guide

> **Privacy reminder:** Always use synthetic demo contracts only. Do not upload real confidential contracts on free-tier Gemini deployments.

## 1. Local Setup

```bash
# Backend
cd backend
source venv/bin/activate
export APP_ENV=development
export ALLOW_DEV_AUTH_BYPASS=true
export EMBEDDING_PROVIDER=local-hash
uvicorn app.main:app --reload

# Frontend (new terminal)
cd frontend
npm run dev
```

## 2. Seed Synthetic Demo Data (Optional)

```bash
backend/venv/bin/python scripts/seed_demo_data.py
```

This creates a clearly labeled **Acme Demo Legal Ops (SYNTHETIC)** workspace with:
- Standard Vendor & SaaS Playbook (4 approved rules)
- 3 synthetic PDFs: Vendor Services Agreement, Enterprise SaaS Subscription Agreement, Mutual NDA
- 2 sample synthetic obligations

## 3. End-to-End Walkthrough

1. Sign in via Firebase Auth on `http://localhost:3000/login`.
2. Open **Company Playbook** and verify approved policies (e.g., Net 30 payment terms, liability cap required).
3. Open **Contracts** and upload a synthetic vendor agreement PDF or DOCX.
4. Click into the contract workspace to inspect page-cited clauses, extracted metadata, and **Hybrid RAG Q&A**.
5. Click **Run AI Review** to execute the stateful `contract_review_graph`. Note it pauses at `waiting_for_approval`.
6. Open **Agent Activity** to inspect real recorded LangGraph nodes (`validate_request` → `classify_contract` → `extract_clauses` → `retrieve_playbook` → `analyse_risks` → `verify_findings` → `human_review_interrupt`).
7. Open **Approval Centre** and click **Approve & Resume**. The graph resumes from checkpoint and persists the final report without re-running upstream nodes.
8. Open **Negotiation**, click **Generate Alternatives**, review side-by-side drafts, **Export DOCX Redline**, and inspect the saved **Vendor Email Draft**.
9. Open **Obligations**, extract obligations from the contract, approve them in **Approval Centre**, and track deadlines.
10. Open **Comparison** to diff two versions of an agreement.
11. Open **Audit History** to inspect immutable-style logs of every action.
