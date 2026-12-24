# LegalMind 2.0 — API Reference

Base URL: `http://localhost:8000` (local) or your Render backend URL.  
Interactive OpenAPI docs: `/docs`.

All `/api/v1/*` endpoints (except `/api/v1/health`, `/api/v1/auth/privacy-notice`, and token-protected `/api/v1/obligations/check-due`) require `Authorization: Bearer <Firebase ID Token>`.

## v1 Platform Endpoints

| Domain | Endpoints |
|---|---|
| Health | `GET /api/v1/health` |
| Auth | `GET /api/v1/auth/me`, `GET /api/v1/auth/privacy-notice` |
| Organizations | `GET /api/v1/organizations/`, `POST /api/v1/organizations/members` |
| Contracts | `POST /api/v1/contracts/`, `GET /api/v1/contracts/`, `GET /api/v1/contracts/{id}`, `DELETE /api/v1/contracts/{id}`, `POST /api/v1/contracts/{id}/upload-version`, `GET /api/v1/contracts/{id}/clauses`, `POST /api/v1/contracts/{id}/ask` |
| Reviews | `POST /api/v1/reviews/`, `GET /api/v1/reviews/{wf_id}`, `GET /api/v1/reviews/{wf_id}/report`, `POST /api/v1/reviews/{wf_id}/resume`, `POST /api/v1/reviews/{wf_id}/cancel` |
| Negotiations | `POST /api/v1/negotiations/{contract_id}/generate`, `GET /api/v1/negotiations/{wf_id}`, `GET /api/v1/negotiations/{contract_id}/redlines`, `GET /api/v1/negotiations/{contract_id}/redline-docx` |
| Comparisons | `POST /api/v1/comparisons/`, `GET /api/v1/comparisons/{wf_id}` |
| Obligations | `POST /api/v1/obligations/`, `POST /api/v1/obligations/extract/{contract_id}`, `POST /api/v1/obligations/check-due`, `GET /api/v1/obligations/`, `GET /api/v1/obligations/{id}`, `PATCH /api/v1/obligations/{id}`, `POST /api/v1/obligations/{id}/complete` |
| Approvals | `GET /api/v1/approvals/`, `GET /api/v1/approvals/{id}`, `POST /api/v1/approvals/{id}/approve`, `POST /api/v1/approvals/{id}/reject` |
| Playbooks & Policies | `POST/GET /api/v1/playbooks/`, `PATCH/DELETE /api/v1/playbooks/{id}`, `POST/GET /api/v1/policies/`, `PATCH /api/v1/policies/{id}` |
| Emails (Draft Only) | `POST /api/v1/emails/draft`, `GET /api/v1/emails/` |
| Agent | `POST /api/v1/agent/run`, `GET /api/v1/agent/tools`, `GET /api/v1/agent/workflows`, `GET /api/v1/agent/workflows/{id}`, `GET /api/v1/agent/workflows/{id}/events` |
| Audit & Admin | `GET /api/v1/audit/`, `GET /api/v1/admin/usage`, `GET /api/v1/admin/system-health`, `GET /api/v1/admin/dashboard-summary` |

## Preserved Legacy Endpoints

`GET /health`, `POST /upload`, `POST /index`, `POST /ask`, `POST /summarize/{doc_id}`, `POST /risks/{doc_id}`
