from __future__ import annotations

import time
from collections.abc import Callable

from app.core.logging import get_logger
from app.modules.ai_providers.providers import (
    AIProviderError,
    AnthropicProvider,
    BaseAIProvider,
    DeterministicAIProvider,
    OpenAIProvider,
)
from app.modules.ai_providers.schemas import (
    FallbackTarget,
    LLMRequest,
    LLMResponse,
    ProviderListResponse,
    ProviderModelConfig,
)

logger = get_logger(__name__)


class AIProviderRegistry:
    """Registry of pluggable AI providers with model discovery and fallback resolution."""

    def __init__(self) -> None:
        self._providers: dict[str, BaseAIProvider] = {}
        self.default_provider = "deterministic"
        self.default_model = "deterministic-rule-v1"

    def register(self, provider: BaseAIProvider) -> None:
        self._providers[provider.name] = provider

    def get(self, provider_name: str) -> BaseAIProvider | None:
        return self._providers.get(provider_name)

    def list_configs(self) -> ProviderListResponse:
        models: list[ProviderModelConfig] = []
        for provider in self._providers.values():
            models.extend(provider.list_models())
        return ProviderListResponse(
            default_provider=self.default_provider,
            default_model=self.default_model,
            providers=models,
        )


def build_default_provider_registry() -> AIProviderRegistry:
    registry = AIProviderRegistry()
    registry.register(DeterministicAIProvider())
    registry.register(OpenAIProvider())
    registry.register(AnthropicProvider())
    return registry


default_provider_registry = build_default_provider_registry()


def execute_llm_call(
    request: LLMRequest,
    *,
    registry: AIProviderRegistry | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> LLMResponse:
    """Execute an LLM call with configured retries, timeouts, fallback chain, and cost tracking."""
    reg = registry or default_provider_registry
    targets: list[FallbackTarget] = [
        FallbackTarget(provider_name=request.provider_name, model_name=request.model_name),
        *request.fallback_chain,
    ]
    # Deduplicate targets while preserving order
    seen: set[tuple[str, str]] = set()
    ordered_targets: list[FallbackTarget] = []
    for t in targets:
        key = (t.provider_name, t.model_name)
        if key not in seen:
            seen.add(key)
            ordered_targets.append(t)

    total_retries = 0
    attempted_providers: list[str] = []
    last_error: Exception | None = None
    overall_start = time.monotonic()

    for idx, target in enumerate(ordered_targets):
        provider = reg.get(target.provider_name)
        if provider is None:
            last_error = AIProviderError(
                f"Unknown AI provider '{target.provider_name}'", retryable=False
            )
            attempted_providers.append(f"{target.provider_name}:{target.model_name}:missing")
            continue

        max_attempts = 1 + request.max_retries
        for attempt in range(max_attempts):
            try:
                response = provider.generate(
                    request,
                    model_name=target.model_name,
                    timeout_seconds=request.timeout_seconds,
                )
                elapsed_ms = max(1, int((time.monotonic() - overall_start) * 1000))
                attempted_providers.append(f"{target.provider_name}:{target.model_name}:ok")
                response.latency_ms = elapsed_ms
                response.retries_attempted = total_retries
                response.fallback_used = idx > 0
                response.attempted_providers = attempted_providers
                logger.info(
                    "ai_provider_call_succeeded",
                    extra={
                        "provider": response.provider_used,
                        "model": response.model_used,
                        "input_tokens": response.input_tokens,
                        "output_tokens": response.output_tokens,
                        "estimated_cost_usd": response.estimated_cost_usd,
                        "retries_attempted": response.retries_attempted,
                        "fallback_used": response.fallback_used,
                        "latency_ms": response.latency_ms,
                    },
                )
                return response
            except AIProviderError as exc:
                last_error = exc
                attempted_providers.append(f"{target.provider_name}:{target.model_name}:err")
                if not exc.retryable or attempt >= request.max_retries:
                    logger.warning(
                        "ai_provider_target_failed",
                        extra={
                            "provider": target.provider_name,
                            "model": target.model_name,
                            "attempt": attempt + 1,
                            "retryable": exc.retryable,
                            "error": str(exc),
                        },
                    )
                    break
                total_retries += 1
                backoff = min(2.0, 0.05 * (2**attempt))
                sleep_fn(backoff)

    raise AIProviderError(
        f"All AI provider targets failed ({', '.join(attempted_providers)}): {last_error}",
        retryable=False,
    )
