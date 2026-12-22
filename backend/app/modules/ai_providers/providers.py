from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.modules.ai_providers.schemas import LLMRequest, LLMResponse, ProviderModelConfig


class AIProviderError(RuntimeError):
    """Base error raised by AI provider calls."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class AIProviderTimeoutError(AIProviderError):
    """Raised when an AI provider call exceeds its configured timeout."""


class AIProviderUnavailableError(AIProviderError):
    """Raised when an AI provider is not configured or cannot be reached."""


def estimate_tokens(text: str) -> int:
    """Estimate token count from text length (roughly 4 chars / 0.75 words per token)."""
    stripped = text.strip()
    if not stripped:
        return 0
    return max(1, int(len(stripped.split()) * 1.35))


def calculate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    *,
    cost_per_1k_input_usd: float,
    cost_per_1k_output_usd: float,
) -> float:
    """Calculate estimated USD cost from token counts and model pricing."""
    cost = (input_tokens / 1000.0) * cost_per_1k_input_usd + (
        output_tokens / 1000.0
    ) * cost_per_1k_output_usd
    return round(cost, 6)


class BaseAIProvider(ABC):
    """Abstract base class for pluggable AI model providers."""

    name: str
    default_model: str

    @abstractmethod
    def list_models(self) -> list[ProviderModelConfig]:
        """Return model configurations supported by this provider."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this provider is configured and ready."""

    @abstractmethod
    def generate(
        self,
        request: LLMRequest,
        *,
        model_name: str,
        timeout_seconds: float,
    ) -> LLMResponse:
        """Execute a single LLM completion attempt without internal retry/fallback."""


class DeterministicAIProvider(BaseAIProvider):
    """Built-in deterministic local AI provider for reliable dev/test/fallback execution."""

    name = "deterministic"
    default_model = "deterministic-rule-v1"

    def list_models(self) -> list[ProviderModelConfig]:
        return [
            ProviderModelConfig(
                provider_name=self.name,
                model_name="deterministic-rule-v1",
                cost_per_1k_input_usd=0.0005,
                cost_per_1k_output_usd=0.0015,
                default_timeout_seconds=10.0,
                default_max_retries=1,
                available=True,
                capabilities=["chat", "json", "agent_tools", "fallback"],
            ),
            ProviderModelConfig(
                provider_name=self.name,
                model_name="deterministic-fast-v1",
                cost_per_1k_input_usd=0.0002,
                cost_per_1k_output_usd=0.0006,
                default_timeout_seconds=5.0,
                default_max_retries=1,
                available=True,
                capabilities=["chat", "json", "fallback"],
            ),
        ]

    def is_available(self) -> bool:
        return True

    def generate(
        self,
        request: LLMRequest,
        *,
        model_name: str,
        timeout_seconds: float,
    ) -> LLMResponse:
        del timeout_seconds
        prompt_text = request.prompt.strip()
        if request.system_prompt:
            combined_in = f"{request.system_prompt.strip()}\n{prompt_text}"
        else:
            combined_in = prompt_text

        stage = str(request.metadata.get("stage", "general"))
        topic = str(request.metadata.get("topic", prompt_text[:80]))
        content = (
            f"[{model_name}:{stage}] Synthesized structured output for '{topic}': "
            "key insights extracted, verified against approved tools, "
            "and formatted for pipeline handoff."
        )

        input_tokens = estimate_tokens(combined_in)
        output_tokens = min(request.max_tokens, estimate_tokens(content))
        total_tokens = input_tokens + output_tokens
        pricing = next(
            (m for m in self.list_models() if m.model_name == model_name),
            self.list_models()[0],
        )
        cost = calculate_cost_usd(
            input_tokens,
            output_tokens,
            cost_per_1k_input_usd=pricing.cost_per_1k_input_usd,
            cost_per_1k_output_usd=pricing.cost_per_1k_output_usd,
        )
        return LLMResponse(
            content=content,
            provider_used=self.name,
            model_used=model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=cost,
            latency_ms=1,
            metadata={"deterministic": True, "stage": stage},
        )


class OpenAIProvider(BaseAIProvider):
    """OpenAI chat completions provider via HTTPX."""

    name = "openai"
    default_model = "gpt-4o-mini"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        self._api_key = api_key or os.getenv("OPENAI_API_KEY")
        self._base_url = (
            base_url or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        ).rstrip("/")

    def list_models(self) -> list[ProviderModelConfig]:
        available = self.is_available()
        return [
            ProviderModelConfig(
                provider_name=self.name,
                model_name="gpt-4o-mini",
                cost_per_1k_input_usd=0.00015,
                cost_per_1k_output_usd=0.0006,
                available=available,
            ),
            ProviderModelConfig(
                provider_name=self.name,
                model_name="gpt-4o",
                cost_per_1k_input_usd=0.0025,
                cost_per_1k_output_usd=0.01,
                available=available,
            ),
        ]

    def is_available(self) -> bool:
        return bool(self._api_key)

    def generate(
        self,
        request: LLMRequest,
        *,
        model_name: str,
        timeout_seconds: float,
    ) -> LLMResponse:
        if not self._api_key:
            raise AIProviderUnavailableError("OPENAI_API_KEY is not configured", retryable=False)

        messages: list[dict[str, str]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        for msg in request.messages:
            messages.append({"role": msg.role, "content": msg.content})
        messages.append({"role": "user", "content": request.prompt})

        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                resp = client.post(
                    f"{self._base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json={
                        "model": model_name,
                        "messages": messages,
                        "max_tokens": request.max_tokens,
                        "temperature": request.temperature,
                    },
                )
        except httpx.TimeoutException as exc:
            raise AIProviderTimeoutError(f"OpenAI request timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(f"OpenAI HTTP error: {exc}", retryable=True) from exc

        if resp.status_code >= 500 or resp.status_code == 429:
            raise AIProviderError(f"OpenAI transient error ({resp.status_code})", retryable=True)
        if resp.status_code >= 400:
            raise AIProviderError(f"OpenAI client error ({resp.status_code})", retryable=False)

        data: dict[str, Any] = resp.json()
        content = str(data["choices"][0]["message"]["content"])
        usage = data.get("usage", {})
        in_tok = int(usage.get("prompt_tokens") or estimate_tokens(request.prompt))
        out_tok = int(usage.get("completion_tokens") or estimate_tokens(content))
        pricing = next(
            (m for m in self.list_models() if m.model_name == model_name),
            self.list_models()[0],
        )
        cost = calculate_cost_usd(
            in_tok,
            out_tok,
            cost_per_1k_input_usd=pricing.cost_per_1k_input_usd,
            cost_per_1k_output_usd=pricing.cost_per_1k_output_usd,
        )
        return LLMResponse(
            content=content,
            provider_used=self.name,
            model_used=model_name,
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=in_tok + out_tok,
            estimated_cost_usd=cost,
            latency_ms=0,
        )


class AnthropicProvider(BaseAIProvider):
    """Anthropic Claude messages provider via HTTPX."""

    name = "anthropic"
    default_model = "claude-3-5-sonnet-latest"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        self._api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self._base_url = (
            base_url or os.getenv("ANTHROPIC_BASE_URL") or "https://api.anthropic.com/v1"
        ).rstrip("/")

    def list_models(self) -> list[ProviderModelConfig]:
        available = self.is_available()
        return [
            ProviderModelConfig(
                provider_name=self.name,
                model_name="claude-3-5-sonnet-latest",
                cost_per_1k_input_usd=0.003,
                cost_per_1k_output_usd=0.015,
                available=available,
            ),
            ProviderModelConfig(
                provider_name=self.name,
                model_name="claude-3-5-haiku-latest",
                cost_per_1k_input_usd=0.0008,
                cost_per_1k_output_usd=0.004,
                available=available,
            ),
        ]

    def is_available(self) -> bool:
        return bool(self._api_key)

    def generate(
        self,
        request: LLMRequest,
        *,
        model_name: str,
        timeout_seconds: float,
    ) -> LLMResponse:
        if not self._api_key:
            raise AIProviderUnavailableError("ANTHROPIC_API_KEY is not configured", retryable=False)

        messages = [
            {"role": m.role, "content": m.content}
            for m in request.messages
            if m.role in ("user", "assistant")
        ]
        messages.append({"role": "user", "content": request.prompt})
        payload: dict[str, Any] = {
            "model": model_name,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "messages": messages,
        }
        if request.system_prompt:
            payload["system"] = request.system_prompt

        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                resp = client.post(
                    f"{self._base_url}/messages",
                    headers={
                        "x-api-key": self._api_key,
                        "anthropic-version": "2023-06-01",
                    },
                    json=payload,
                )
        except httpx.TimeoutException as exc:
            raise AIProviderTimeoutError(f"Anthropic request timed out: {exc}") from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(f"Anthropic HTTP error: {exc}", retryable=True) from exc

        if resp.status_code >= 500 or resp.status_code == 429:
            raise AIProviderError(f"Anthropic transient error ({resp.status_code})", retryable=True)
        if resp.status_code >= 400:
            raise AIProviderError(f"Anthropic client error ({resp.status_code})", retryable=False)

        data: dict[str, Any] = resp.json()
        content = str(data["content"][0]["text"])
        usage = data.get("usage", {})
        in_tok = int(usage.get("input_tokens") or estimate_tokens(request.prompt))
        out_tok = int(usage.get("output_tokens") or estimate_tokens(content))
        pricing = next(
            (m for m in self.list_models() if m.model_name == model_name),
            self.list_models()[0],
        )
        cost = calculate_cost_usd(
            in_tok,
            out_tok,
            cost_per_1k_input_usd=pricing.cost_per_1k_input_usd,
            cost_per_1k_output_usd=pricing.cost_per_1k_output_usd,
        )
        return LLMResponse(
            content=content,
            provider_used=self.name,
            model_used=model_name,
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=in_tok + out_tok,
            estimated_cost_usd=cost,
            latency_ms=0,
        )
