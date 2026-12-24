# LegalMind 2.0 — Free-Tier Deployment Guide

LegalMind 2.0 is designed to run entirely on free-tier infrastructure (no paid billing required):

- **Frontend**: Vercel Hobby (Next.js 16)
- **Backend**: Render Free (Dockerized FastAPI)
- **Database + Storage**: Supabase Free (PostgreSQL + `pgvector` + private Storage bucket)
- **Auth**: Firebase Authentication (Spark free tier)
- **LLM**: Google Gemini API (Google AI Studio free tier), optional Groq free tier (`ENABLE_LLM_FALLBACK=false` by default)

## 1. Supabase Setup

1. Create a free Supabase project.
2. Open **SQL Editor** and run:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   CREATE EXTENSION IF NOT EXISTS pg_trgm;
   ```
3. Under **Storage**, create a **private** bucket named `legalmind-private` (do NOT make it public).
4. Copy:
   - `DATABASE_URL` (use the session/direct Postgres connection string)
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY` (backend only — never put in frontend!)

## 2. Backend Deployment (Render Free)

1. Push this repo to GitHub.
2. Create a new Web Service from `render.yaml` (Docker runtime, Free plan).
3. Set secrets in Render Dashboard: `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `FIREBASE_PROJECT_ID`, `GEMINI_API_KEY`, `FRONTEND_URL`, `CORS_ORIGINS`, `SCHEDULER_SECRET_TOKEN`.
4. The Docker `CMD` automatically runs `alembic upgrade head` before starting `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`.
5. Health check path: `/api/v1/health`.

## 3. Frontend Deployment (Vercel Hobby)

1. Import the GitHub repository in Vercel and set **Root Directory** to `frontend`.
2. Add environment variables:
   - `NEXT_PUBLIC_API_URL=https://<your-render-service>.onrender.com`
   - `NEXT_PUBLIC_FIREBASE_API_KEY`
   - `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN`
   - `NEXT_PUBLIC_FIREBASE_PROJECT_ID`
3. Deploy.

## 4. Optional Scheduled Obligation Check

Add GitHub Actions repository secrets `BACKEND_URL` and `SCHEDULER_SECRET_TOKEN` to enable `.github/workflows/obligation-check.yml`.

## Free-Tier Limitations

- **Render Free cold starts**: Services sleep after inactivity; first request may take 30–60s.
- **Supabase inactivity pause**: Free projects pause after ~7 days of inactivity and require manual resume.
- **Database/Storage quotas**: Stay within Supabase Free limits (500 MB DB, 1 GB storage).
- **LLM quotas**: Gemini and Groq free tiers enforce daily/per-minute limits. LegalMind returns clear retry messages instead of paid fallbacks.
- **Reminders**: Scheduled GitHub Actions runs are best-effort, not real-time guarantees.
- **Privacy**: Gemini free tier may retain prompts for product improvement — use synthetic contracts only.
