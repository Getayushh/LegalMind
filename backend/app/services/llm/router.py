from __future__ import annotations

import logging
import random
import time
from typing import Callable

from sqlalchemy.orm import Session

from app.config.settings import Settings, get_settings
from app.models.entities import ModelUsageLog
from app.services.llm.base import (
    BaseLLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    RateLimitLLMError,
)
from app.services.llm.providers import GeminiProvider, GroqProvider, MockProvider

logger = logging.getLogger(__name__)


class LLMRouter:
    """
    Centralized LLM router enforcing:
      - Explicit privacy gate: fallback to a second provider happens ONLY if
        ENABLE_LLM_FALLBACK=true (never silently transmits documents elsewhere).
      - Bounded exponential backoff with jitter on retryable errors.
      - Context-window truncation safety.
      - Optional usage persistence to model_usage_logs.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        primary: BaseLLMProvider | None = None,
        secondary: BaseLLMProvider | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self.sleep_fn = sleep_fn
        if primary is not None:
            self.primary = primary
            self.secondary = secondary
        else:
            self.primary, self.secondary = self._build_providers(self.settings)

    def _build_providers(
        self, settings: Settings
    ) -> tuple[BaseLLMProvider, BaseLLMProvider | None]:
        gemini = GeminiProvider(settings.gemini_api_key, settings.resolved_gemini_model)
        groq = GroqProvider(settings.groq_api_key, settings.resolved_groq_model)
        mock = MockProvider()

        if settings.llm_provider == "mock":
            return mock, None
        if settings.llm_provider == "groq":
            fallback = gemini if settings.enable_llm_fallback and gemini.is_configured() else None
            return groq, fallback
        # Default primary: Gemini
        fallback = groq if settings.enable_llm_fallback and groq.is_configured() else None
        return gemini, fallback

    def _truncate_request(self, request: LLMRequest) -> LLMRequest:
        max_chars = self.settings.llm_max_context_chars
        if len(request.user_prompt) <= max_chars:
            return request
        logger.warning(
            "Truncating LLM user prompt from %d to %d chars", len(request.user_prompt), max_chars
        )
        return LLMRequest(
            system_prompt=request.system_prompt,
            user_prompt=request.user_prompt[:max_chars] + "\n\n[TRUNCATED DUE TO CONTEXT LIMIT]",
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            json_mode=request.json_mode,
        )

    def _invoke_with_retry(self, provider: BaseLLMProvider, request: LLMRequest) -> LLMResponse:
        max_retries = max(0, self.settings.llm_max_retries)
        last_exc: LLMProviderError | None = None
        for attempt in range(max_retries + 1):
            try:
                return provider.generate(request, timeout=float(self.settings.llm_timeout_seconds))
            except LLMProviderError as exc:
                last_exc = exc
                if not exc.retryable or attempt >= max_retries:
                    raise
                base_wait = (
                    min(exc.retry_after, 15.0)
                    if isinstance(exc, RateLimitLLMError) and exc.retry_after
                    else min(2.0**attempt, 8.0)
                )
                delay = base_wait + random.uniform(0.1, 0.5)
                logger.warning(
                    "LLM %s retryable error (%s); attempt %d/%d sleeping %.2fs",
                    provider.name,
                    type(exc).__name__,
                    attempt + 1,
                    max_retries,
                    delay,
                )
                self.sleep_fn(delay)
        assert last_exc is not None
        raise last_exc

    def generate(
        self,
        request: LLMRequest,
        *,
        db: Session | None = None,
        organization_id: str | None = None,
        workflow_id: str | None = None,
    ) -> LLMResponse:
        safe_request = self._truncate_request(request)
        providers: list[BaseLLMProvider] = [self.primary]
        if self.settings.enable_llm_fallback and self.secondary is not None:
            providers.append(self.secondary)

        last_error: LLMProviderError | None = None
        for provider in providers:
            try:
                response = self._invoke_with_retry(provider, safe_request)
                self._log_usage(db, organization_id, workflow_id, response, status="ok")
                return response
            except LLMProviderError as exc:
                last_error = exc
                self._log_usage(
                    db,
                    organization_id,
                    workflow_id,
                    LLMResponse(content="", provider=provider.name, model=provider.model),
                    status="error",
                )
                if self.settings.enable_llm_fallback and self.secondary is not None and provider is self.primary:
                    logger.warning(
                        "Primary LLM %s failed; explicit ENABLE_LLM_FALLBACK=true allows trying %s",
                        provider.name,
                        self.secondary.name,
                    )
                    continue
                raise

        assert last_error is not None
        raise last_error

    def _log_usage(
        self,
        db: Session | None,
        organization_id: str | None,
        workflow_id: str | None,
        response: LLMResponse,
        *,
        status: str,
    ) -> None:
        if db is None or not organization_id:
            return
        try:
            entry = ModelUsageLog(
                organization_id=organization_id,
                workflow_id=workflow_id,
                provider=response.provider,
                model_name=response.model,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                request_status=status,
                estimated_cost=0.0,  # free-tier deployment
                latency_ms=response.latency_ms,
            )
            db.add(entry)
            db.flush()
        except Exception as exc:
            logger.warning("Failed to record model usage log: %s", type(exc).__name__)

    def health(self) -> dict[str, object]:
        return {
            "primary": self.primary.health_check(),
            "secondary": self.secondary.health_check() if self.secondary else None,
            "fallback_enabled": self.settings.enable_llm_fallback,
        }


def get_llm_router() -> LLMRouter:
    return LLMRouter(settings=get_settings())
