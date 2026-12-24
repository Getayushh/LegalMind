from __future__ import annotations

from functools import lru_cache
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Load .env before settings initialization without overriding existing env vars
load_dotenv(override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "LegalMind 2.0 API"
    app_version: str = "2.0.0"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_debug: bool = False
    log_level: str = "INFO"

    # URLs & CORS
    frontend_url: str = "http://localhost:3000"
    backend_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database (Supabase Free PostgreSQL + pgvector in production; SQLite for tests/local dev)
    database_url: str = "sqlite:///./legalmind_dev.db"
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_echo: bool = False

    # Supabase Storage (private bucket)
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "legalmind-private"
    signed_url_ttl_seconds: int = 300

    # Authentication (Firebase)
    firebase_project_id: str = ""
    firebase_service_account_json: str = ""
    allow_dev_auth_bypass: bool = False

    # Scheduled Obligation Check Token (for optional GitHub Actions cron)
    scheduler_secret_token: str = ""

    # LLM Providers (Free-tier only; Gemini primary, Groq optional fallback)
    llm_provider: Literal["gemini", "groq", "mock"] = "gemini"
    enable_llm_fallback: bool = False
    gemini_api_key: str = ""
    gemini_model: str = ""
    groq_api_key: str = ""
    groq_model: str = ""
    llm_timeout_seconds: int = 45
    llm_max_retries: int = 3
    llm_max_context_chars: int = 32000

    # Embeddings
    embedding_provider: Literal["gemini", "jina", "huggingface", "local-hash"] = "gemini"
    embedding_model: str = ""
    embedding_dimensions: int = 768
    jina_api_key: str = ""
    hf_api_key: str = ""

    # Upload & Document Limits
    max_upload_mb: int = 15
    enable_ocr_fallback: bool = False
    temp_upload_dir: str = ""

    # Agent Guardrails
    agent_max_steps: int = 25
    agent_max_tool_calls: int = 40
    agent_max_node_retries: int = 2
    agent_max_duration_seconds: int = 180
    enable_postgres_checkpointer: bool = True

    # Rate Limiting
    rate_limit_requests_per_minute: int = 60
    investigate_rate_limit_per_minute: int = 4
    investigate_max_tool_turns: int = 3
    investigate_model: str = ""

    @field_validator("max_upload_mb")
    @classmethod
    def validate_upload_limit(cls, value: int) -> int:
        if value < 1 or value > 50:
            raise ValueError("MAX_UPLOAD_MB must be between 1 and 50.")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        if self.frontend_url and self.frontend_url not in origins:
            origins.append(self.frontend_url)
        return origins

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgres")

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def resolved_gemini_model(self) -> str:
        return self.gemini_model.strip() or "gemini-2.5-flash"

    @property
    def resolved_groq_model(self) -> str:
        return self.groq_model.strip() or "qwen/qwen3.8-27b"

    @property
    def resolved_embedding_model(self) -> str:
        if self.embedding_model.strip():
            return self.embedding_model.strip()
        if self.embedding_provider == "gemini":
            return "gemini-embedding-001"
        if self.embedding_provider == "jina":
            return "jina-embeddings-v3"
        if self.embedding_provider == "huggingface":
            return "sentence-transformers/all-MiniLM-L6-v2"
        return "local-deterministic-hash-v1"

    def normalized_database_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            return url.replace("postgres://", "postgresql+psycopg://", 1)
        if url.startswith("postgresql://") and "+psycopg" not in url:
            return url.replace("postgresql://", "postgresql+psycopg://", 1)
        return url

    def privacy_notice(self) -> dict[str, object]:
        return {
            "provider": self.llm_provider,
            "fallback_enabled": self.enable_llm_fallback,
            "free_tier_warning": (
                "Free-tier AI warning: Google Gemini's free tier may use submitted content "
                "to improve Google products. Do NOT upload confidential, privileged, or "
                "personally identifiable real-world legal documents. Use synthetic contracts "
                "for demonstration and testing."
            ),
            "not_legal_advice": (
                "LegalMind 2.0 provides automated contract analysis support only and does "
                "not constitute legal advice or lawyer approval."
            ),
        }

    # Explicit field kept to document optional demo seed control
    allow_demo_seed: bool = Field(default=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
