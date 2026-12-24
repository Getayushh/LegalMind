from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class LLMProviderError(RuntimeError):
    def __init__(self, message: str, provider: str = "unknown", retryable: bool = False) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


class RateLimitLLMError(LLMProviderError):
    def __init__(self, message: str, provider: str = "unknown", retry_after: float | None = None) -> None:
        super().__init__(message, provider=provider, retryable=True)
        self.retry_after = retry_after


class TimeoutLLMError(LLMProviderError):
    def __init__(self, message: str, provider: str = "unknown") -> None:
        super().__init__(message, provider=provider, retryable=True)


@dataclass
class LLMRequest:
    system_prompt: str
    user_prompt: str
    temperature: float = 0.0
    max_tokens: int = 2048
    json_mode: bool = False


@dataclass
class LLMResponse:
    content: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    is_mock: bool = False
    metadata: dict = field(default_factory=dict)


class BaseLLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    def generate(self, request: LLMRequest, timeout: float = 45.0) -> LLMResponse: ...

    def health_check(self) -> dict[str, object]:
        return {
            "provider": self.name,
            "model": self.model,
            "configured": self.is_configured(),
        }
