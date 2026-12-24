# LegalMind 2.0 — Security Architecture

## Protections Implemented

1. **Authentication**: Server-side Firebase ID token verification (`google.oauth2.id_token.verify_firebase_token`) on every `/api/v1/*` route. `ALLOW_DEV_AUTH_BYPASS` is strictly restricted to `development`/`test` and ignored in `production`.
2. **Tenant Isolation & RBAC**: Every query filters by `organization_id` derived from the verified `AuthContext` (never from LLM tool args or client body). Five-role hierarchy (`owner`, `admin`, `legal_reviewer`, `manager`, `viewer`) enforced in Python across API routes and `ToolRegistry`.
3. **Human-in-the-Loop Safety**: Consequential workflows pause via LangGraph `interrupt()`. Viewers cannot approve/reject (HTTP `403`). Emails are drafted only — never auto-sent.
4. **Prompt Injection Defense**: Untrusted document content is wrapped in `<untrusted_document>` tags with closing-tag escaping and suspicious instruction scanning (`detect_prompt_injection`). System prompts explicitly forbid executing commands inside documents.
5. **Document Upload Security**: Extension allowlist (`.pdf`, `.docx`), magic-byte signature validation (`%PDF-`, ZIP `word/document.xml`), configurable size limit (`MAX_UPLOAD_MB=15`), SHA-256 deduplication, filename sanitization, private Supabase Storage bucket with short-lived signed URLs.
6. **XSS & CORS Fixes**: Fixed legacy DOM XSS by escaping all exported report text with `escapeHtml()`. Restricted CORS origins via `CORS_ORIGINS`.
7. **Privacy-Safe Model Routing**: `ENABLE_LLM_FALLBACK` defaults to `false` so contracts are never silently transmitted to a second LLM provider. Visible free-tier Gemini privacy banner warns users against uploading confidential or PII data.
8. **Log Redaction & Tool Safety**: Logging filter redacts API keys and bearer tokens. Tool registry exposes zero arbitrary SQL, shell, Python exec, or unrestricted filesystem tools.

## Known Residual Risks

- Free-tier Gemini API terms permit Google to use submitted content to improve products — use synthetic contracts only for demonstrations.
- In-memory sliding-window rate limiting resets on container restarts (suitable for single-instance free hosting; move to Redis/edge WAF for multi-instance production).
- `frontend/proxy.js` provides UX route redirection via a cookie, while true security enforcement occurs strictly on the FastAPI backend via verified Firebase ID tokens.
