from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

ProviderFamily = Literal["openai", "anthropic", "gemini", "internal"]


class ProviderError(RuntimeError):
    """Raised when an AI provider call fails."""


class ProviderTimeoutError(ProviderError):
    """Raised when an AI provider request exceeds its configured timeout."""


class ProviderExhaustedError(ProviderError):
    """Raised when the primary model and all fallback models fail."""

    def __init__(self, message: str, *, attempts: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.attempts = attempts


@dataclass(frozen=True, slots=True)
class ModelConfig:
    """Configuration and pricing metadata for an AI model routed via OpenRouter."""

    model_id: str
    provider: ProviderFamily
    display_name: str
    input_cost_per_1k_usd: float
    output_cost_per_1k_usd: float
    max_tokens: int = 8192
    timeout_seconds: float = 30.0
    supports_json_mode: bool = True


MODEL_REGISTRY: dict[str, ModelConfig] = {
    "openai/gpt-4o-mini": ModelConfig(
        model_id="openai/gpt-4o-mini",
        provider="openai",
        display_name="OpenAI GPT-4o Mini",
        input_cost_per_1k_usd=0.00015,
        output_cost_per_1k_usd=0.0006,
        max_tokens=16384,
        timeout_seconds=30.0,
    ),
    "openai/gpt-4o": ModelConfig(
        model_id="openai/gpt-4o",
        provider="openai",
        display_name="OpenAI GPT-4o",
        input_cost_per_1k_usd=0.0025,
        output_cost_per_1k_usd=0.01,
        max_tokens=16384,
        timeout_seconds=45.0,
    ),
    "anthropic/claude-3.5-haiku": ModelConfig(
        model_id="anthropic/claude-3.5-haiku",
        provider="anthropic",
        display_name="Anthropic Claude 3.5 Haiku",
        input_cost_per_1k_usd=0.0008,
        output_cost_per_1k_usd=0.004,
        max_tokens=8192,
        timeout_seconds=30.0,
    ),
    "anthropic/claude-3.5-sonnet": ModelConfig(
        model_id="anthropic/claude-3.5-sonnet",
        provider="anthropic",
        display_name="Anthropic Claude 3.5 Sonnet",
        input_cost_per_1k_usd=0.003,
        output_cost_per_1k_usd=0.015,
        max_tokens=8192,
        timeout_seconds=45.0,
    ),
    "google/gemini-2.0-flash-001": ModelConfig(
        model_id="google/gemini-2.0-flash-001",
        provider="gemini",
        display_name="Google Gemini 2.0 Flash",
        input_cost_per_1k_usd=0.0001,
        output_cost_per_1k_usd=0.0004,
        max_tokens=8192,
        timeout_seconds=30.0,
    ),
    "google/gemini-2.5-pro": ModelConfig(
        model_id="google/gemini-2.5-pro",
        provider="gemini",
        display_name="Google Gemini 2.5 Pro",
        input_cost_per_1k_usd=0.00125,
        output_cost_per_1k_usd=0.01,
        max_tokens=16384,
        timeout_seconds=60.0,
    ),
    "research-verifier-v1": ModelConfig(
        model_id="research-verifier-v1",
        provider="internal",
        display_name="DiscoverX Research Verifier v1",
        input_cost_per_1k_usd=0.0015,
        output_cost_per_1k_usd=0.006,
        max_tokens=8192,
        timeout_seconds=15.0,
    ),
}

DEFAULT_FALLBACK_CHAIN: list[str] = [
    "openai/gpt-4o-mini",
    "anthropic/claude-3.5-haiku",
    "google/gemini-2.0-flash-001",
]


def get_model_config(model_id: str) -> ModelConfig:
    """Return ModelConfig for a known model or infer provider defaults for custom IDs."""
    if model_id in MODEL_REGISTRY:
        return MODEL_REGISTRY[model_id]
    lowered = model_id.lower()
    provider: ProviderFamily = "openai"
    if "anthropic" in lowered or "claude" in lowered:
        provider = "anthropic"
    elif "google" in lowered or "gemini" in lowered:
        provider = "gemini"
    elif "verifier" in lowered:
        provider = "internal"
    return ModelConfig(
        model_id=model_id,
        provider=provider,
        display_name=model_id,
        input_cost_per_1k_usd=0.0015,
        output_cost_per_1k_usd=0.006,
    )


def estimate_tokens(text: str) -> int:
    """Estimate token count deterministically from text length."""
    words = len(text.split())
    return max(1, words * 2)


def estimate_cost_usd(model_id: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a model call given input and output token counts."""
    cfg = get_model_config(model_id)
    cost = ((max(0, input_tokens) / 1000.0) * cfg.input_cost_per_1k_usd) + (
        (max(0, output_tokens) / 1000.0) * cfg.output_cost_per_1k_usd
    )
    return round(cost, 6)


@dataclass(slots=True)
class ProviderResponse:
    """Normalized response from an AI provider invocation."""

    model_used: str
    provider: ProviderFamily
    content: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    duration_ms: int
    retries: int = 0
    failures: int = 0
    fallback_used: bool = False
    attempts: list[dict[str, Any]] = field(default_factory=list)


class OpenRouterProvider:
    """Unified OpenRouter client supporting OpenAI, Anthropic, and Gemini models."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        default_model: str | None = None,
        fallback_models: list[str] | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        transport: httpx.BaseTransport | None = None,
        settings: Settings | None = None,
    ) -> None:
        cfg = settings or get_settings()
        self.api_key = api_key if api_key is not None else cfg.openrouter_api_key
        self.base_url = (base_url or cfg.openrouter_base_url).rstrip("/")
        self.default_model = default_model or cfg.ai_default_model
        self.fallback_models = (
            list(fallback_models)
            if fallback_models is not None
            else list(cfg.ai_fallback_models or DEFAULT_FALLBACK_CHAIN)
        )
        self.timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else cfg.ai_request_timeout_seconds
        )
        self.max_retries = max_retries if max_retries is not None else cfg.ai_max_retries
        self._transport = transport

    def _build_model_chain(
        self, primary_model: str | None, fallback_models: list[str] | None
    ) -> list[str]:
        primary = primary_model or self.default_model
        chain: list[str] = [primary]
        for candidate in fallback_models if fallback_models is not None else self.fallback_models:
            if candidate not in chain:
                chain.append(candidate)
        return chain

    def _call_openrouter(
        self,
        *,
        model_cfg: ModelConfig,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://discoverx.ai",
            "X-Title": "DiscoverX AI",
        }
        payload: dict[str, Any] = {
            "model": model_cfg.model_id,
            "messages": messages,
            "max_tokens": min(max_tokens, model_cfg.max_tokens),
            "temperature": temperature,
        }
        client_kwargs: dict[str, Any] = {"timeout": timeout_seconds}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        with httpx.Client(**client_kwargs) as client:
            response = client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
            if response.status_code >= 400:
                raise ProviderError(
                    f"OpenRouter returned HTTP {response.status_code} for {model_cfg.model_id}"
                )
            data = response.json()
            if not isinstance(data, dict) or not data.get("choices"):
                raise ProviderError(f"OpenRouter returned invalid payload for {model_cfg.model_id}")
            return data

    @staticmethod
    def _build_messages(prompt: str, system_prompt: str | None) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        return messages

    @staticmethod
    def _generate_offline_response(
        requested_cfg: ModelConfig,
        prompt: str,
        system_prompt: str | None,
        t0: float,
    ) -> ProviderResponse:
        input_tokens = estimate_tokens((system_prompt or "") + " " + prompt)
        content = prompt.strip()
        output_tokens = estimate_tokens(content)
        return ProviderResponse(
            model_used=requested_cfg.model_id,
            provider=requested_cfg.provider,
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            estimated_cost_usd=estimate_cost_usd(
                requested_cfg.model_id, input_tokens, output_tokens
            ),
            duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            retries=0,
            failures=0,
            fallback_used=False,
            attempts=[{"model": requested_cfg.model_id, "status": "completed", "attempt": 1}],
        )

    @staticmethod
    def _build_success_response(
        *,
        data: dict[str, Any],
        model_cfg: ModelConfig,
        prompt: str,
        system_prompt: str | None,
        attempt_num: int,
        attempt_t0: float,
        t0: float,
        chain_idx: int,
        counters: dict[str, int],
        attempts: list[dict[str, Any]],
    ) -> ProviderResponse:
        choices = data["choices"]
        message = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
        content = str(message.get("content") or "").strip()
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        fallback_in = estimate_tokens((system_prompt or "") + " " + prompt)
        input_tokens = int(usage.get("prompt_tokens") or fallback_in)
        output_tokens = int(usage.get("completion_tokens") or estimate_tokens(content or "ok"))
        total_tokens = int(usage.get("total_tokens") or (input_tokens + output_tokens))
        cost_usd = estimate_cost_usd(model_cfg.model_id, input_tokens, output_tokens)
        attempts.append(
            {
                "model": model_cfg.model_id,
                "provider": model_cfg.provider,
                "status": "completed",
                "attempt": attempt_num,
                "duration_ms": max(1, int((time.monotonic() - attempt_t0) * 1000)),
            }
        )
        return ProviderResponse(
            model_used=model_cfg.model_id,
            provider=model_cfg.provider,
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=cost_usd,
            duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            retries=counters["retries"],
            failures=counters["failures"],
            fallback_used=chain_idx > 0,
            attempts=attempts,
        )

    def _record_failed_attempt(
        self,
        *,
        model_cfg: ModelConfig,
        attempt_num: int,
        attempt_t0: float,
        status: str,
        error: str,
        counters: dict[str, int],
        attempts: list[dict[str, Any]],
    ) -> None:
        counters["failures"] += 1
        if attempt_num <= self.max_retries:
            counters["retries"] += 1
        attempts.append(
            {
                "model": model_cfg.model_id,
                "provider": model_cfg.provider,
                "status": status,
                "attempt": attempt_num,
                "error": error,
                "duration_ms": max(1, int((time.monotonic() - attempt_t0) * 1000)),
            }
        )

    def _attempt_model_with_retries(
        self,
        *,
        model_cfg: ModelConfig,
        messages: list[dict[str, str]],
        prompt: str,
        system_prompt: str | None,
        max_tokens: int,
        temperature: float,
        effective_timeout: float,
        t0: float,
        chain_idx: int,
        counters: dict[str, int],
        attempts: list[dict[str, Any]],
    ) -> ProviderResponse | None:
        for attempt_num in range(1, self.max_retries + 2):
            attempt_t0 = time.monotonic()
            try:
                data = self._call_openrouter(
                    model_cfg=model_cfg,
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    timeout_seconds=effective_timeout,
                )
                return self._build_success_response(
                    data=data,
                    model_cfg=model_cfg,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    attempt_num=attempt_num,
                    attempt_t0=attempt_t0,
                    t0=t0,
                    chain_idx=chain_idx,
                    counters=counters,
                    attempts=attempts,
                )
            except httpx.TimeoutException as exc:
                self._record_failed_attempt(
                    model_cfg=model_cfg,
                    attempt_num=attempt_num,
                    attempt_t0=attempt_t0,
                    status="timeout",
                    error=str(exc) or "request timed out",
                    counters=counters,
                    attempts=attempts,
                )
            except ProviderError as exc:
                self._record_failed_attempt(
                    model_cfg=model_cfg,
                    attempt_num=attempt_num,
                    attempt_t0=attempt_t0,
                    status="failed",
                    error=str(exc),
                    counters=counters,
                    attempts=attempts,
                )
        return None

    def generate(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.2,
        fallback_models: list[str] | None = None,
        timeout_seconds: float | None = None,
    ) -> ProviderResponse:
        """Invoke OpenRouter with retries, timeouts, fallback chain, and cost estimation."""
        t0 = time.monotonic()
        requested_model = model or self.default_model
        requested_cfg = get_model_config(requested_model)

        # Deterministic offline verifier mode or missing API key
        if requested_cfg.provider == "internal" or not self.api_key:
            return self._generate_offline_response(requested_cfg, prompt, system_prompt, t0)

        messages = self._build_messages(prompt, system_prompt)
        chain = self._build_model_chain(requested_model, fallback_models)
        attempts: list[dict[str, Any]] = []
        counters = {"retries": 0, "failures": 0}

        for chain_idx, candidate_id in enumerate(chain):
            model_cfg = get_model_config(candidate_id)
            if model_cfg.provider == "internal":
                continue
            effective_timeout = (
                timeout_seconds
                if timeout_seconds is not None
                else min(self.timeout_seconds, model_cfg.timeout_seconds)
            )
            response = self._attempt_model_with_retries(
                model_cfg=model_cfg,
                messages=messages,
                prompt=prompt,
                system_prompt=system_prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                effective_timeout=effective_timeout,
                t0=t0,
                chain_idx=chain_idx,
                counters=counters,
                attempts=attempts,
            )
            if response is not None:
                return response

        raise ProviderExhaustedError(
            f"All AI models in chain {chain} failed after {counters['failures']} failures",
            attempts=attempts,
        )
