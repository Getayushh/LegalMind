from __future__ import annotations

import json
import re
import time
from typing import Callable

from langchain_core.messages import HumanMessage, SystemMessage

from app.services.llm.base import (
    BaseLLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    RateLimitLLMError,
    TimeoutLLMError,
)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


def _extract_text_content(raw_content: object) -> str:
    """
    Extracts clean plain/markdown text from LangChain message content.
    Fixes langchain-google-genai v4+ returning list-of-dicts blocks such as:
    [{'type': 'text', 'text': '...', 'extras': {'signature': '...'}}].
    """
    if isinstance(raw_content, str):
        return raw_content
    if isinstance(raw_content, list):
        parts: list[str] = []
        for item in raw_content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get("type") in (None, "text") and item.get("text"):
                    parts.append(str(item["text"]))
        return "\n".join(parts).strip()
    return str(raw_content)


def _classify_error(exc: Exception, provider: str) -> LLMProviderError:
    msg = str(exc)
    low = msg.lower()
    if "429" in msg or "rate_limit" in low or "resource_exhausted" in low or "quota" in low:
        match = re.search(r"retry\s+in\s+(\d+(?:\.\d+)?)", low)
        retry_after = float(match.group(1)) if match else None
        return RateLimitLLMError(
            f"{provider} free-tier rate limit or quota reached. Please retry later.",
            provider=provider,
            retry_after=retry_after,
        )
    if "timeout" in low or "timed out" in low or isinstance(exc, TimeoutError):
        return TimeoutLLMError(f"{provider} request timed out.", provider=provider)
    return LLMProviderError(f"{provider} error: {msg[:240]}", provider=provider, retryable=False)


class GeminiProvider(BaseLLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def generate(self, request: LLMRequest, timeout: float = 45.0) -> LLMResponse:
        if not self.is_configured():
            raise LLMProviderError(
                "Gemini API key is missing. Set GEMINI_API_KEY in the environment.",
                provider=self.name,
            )
        from langchain_google_genai import ChatGoogleGenerativeAI

        start = time.monotonic()
        try:
            extra_kwargs: dict = {}
            if "2.5-flash" in self.model and not request.json_mode:
                # Disable hidden thinking tokens for fast, free-tier-friendly Q&A responses
                extra_kwargs["thinking_budget"] = 0
            llm = ChatGoogleGenerativeAI(
                model=self.model,
                google_api_key=self.api_key,
                temperature=request.temperature,
                max_output_tokens=request.max_tokens,
                timeout=timeout,
                **extra_kwargs,
            )
            messages = [
                SystemMessage(content=request.system_prompt),
                HumanMessage(content=request.user_prompt),
            ]
            result = llm.invoke(messages)
            content = _extract_text_content(result.content)
            usage = getattr(result, "usage_metadata", None) or {}
            in_tok = int(usage.get("input_tokens") or _estimate_tokens(request.system_prompt + request.user_prompt))
            out_tok = int(usage.get("output_tokens") or _estimate_tokens(content))
            return LLMResponse(
                content=content,
                provider=self.name,
                model=self.model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        except LLMProviderError:
            raise
        except Exception as exc:
            raise _classify_error(exc, self.name) from exc


class GroqProvider(BaseLLMProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def generate(self, request: LLMRequest, timeout: float = 45.0) -> LLMResponse:
        if not self.is_configured():
            raise LLMProviderError(
                "Groq API key is missing. Set GROQ_API_KEY in the environment.",
                provider=self.name,
            )
        from langchain_groq import ChatGroq

        start = time.monotonic()
        try:
            llm = ChatGroq(
                model=self.model,
                api_key=self.api_key,
                temperature=request.temperature,
                max_tokens=request.max_tokens,
                timeout=timeout,
            )
            messages = [
                SystemMessage(content=request.system_prompt),
                HumanMessage(content=request.user_prompt),
            ]
            result = llm.invoke(messages)
            content = _extract_text_content(result.content)
            usage = getattr(result, "usage_metadata", None) or {}
            in_tok = int(usage.get("input_tokens") or _estimate_tokens(request.system_prompt + request.user_prompt))
            out_tok = int(usage.get("output_tokens") or _estimate_tokens(content))
            return LLMResponse(
                content=content,
                provider=self.name,
                model=self.model,
                input_tokens=in_tok,
                output_tokens=out_tok,
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        except LLMProviderError:
            raise
        except Exception as exc:
            raise _classify_error(exc, self.name) from exc


class MockProvider(BaseLLMProvider):
    """
    Deterministic mock provider STRICTLY for unit testing and explicitly labeled
    offline development scenarios. Never disguised as real AI inference.
    """

    name = "mock"

    def __init__(
        self,
        model: str = "mock-deterministic-v1",
        handler: Callable[[LLMRequest], str] | None = None,
    ) -> None:
        self.model = model
        self._handler = handler

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest, timeout: float = 45.0) -> LLMResponse:
        start = time.monotonic()
        if self._handler is not None:
            content = self._handler(request)
        elif request.json_mode:
            content = json.dumps({"note": "mock_provider_output", "items": []})
        else:
            content = (
                "[MOCK PROVIDER — NOT REAL AI INFERENCE] "
                "Configure GEMINI_API_KEY (or GROQ_API_KEY) for live model analysis."
            )
        return LLMResponse(
            content=content,
            provider=self.name,
            model=self.model,
            input_tokens=_estimate_tokens(request.system_prompt + request.user_prompt),
            output_tokens=_estimate_tokens(content),
            latency_ms=int((time.monotonic() - start) * 1000),
            is_mock=True,
        )
