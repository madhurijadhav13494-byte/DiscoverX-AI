from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ProviderModelConfig(BaseModel):
    """Model configuration and pricing metadata for an AI provider."""

    provider_name: str = Field(min_length=1, max_length=64)
    model_name: str = Field(min_length=1, max_length=120)
    cost_per_1k_input_usd: float = Field(default=0.0005, ge=0.0)
    cost_per_1k_output_usd: float = Field(default=0.0015, ge=0.0)
    default_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    default_max_retries: int = Field(default=2, ge=0, le=10)
    available: bool = True
    capabilities: list[str] = Field(default_factory=lambda: ["chat", "json", "agent_tools"])


class LLMMessage(BaseModel):
    """Single message in an LLM conversation."""

    role: Literal["system", "user", "assistant", "tool"] = "user"
    content: str = Field(min_length=1)


class FallbackTarget(BaseModel):
    """Fallback provider and model pair."""

    provider_name: str = Field(min_length=1, max_length=64)
    model_name: str = Field(min_length=1, max_length=120)


class LLMRequest(BaseModel):
    """Typed request payload for any agent LLM call."""

    prompt: str = Field(min_length=1)
    system_prompt: str | None = None
    messages: list[LLMMessage] = Field(default_factory=list)
    provider_name: str = Field(default="deterministic", min_length=1, max_length=64)
    model_name: str = Field(default="deterministic-rule-v1", min_length=1, max_length=120)
    max_tokens: int = Field(default=2048, ge=1, le=128000)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    max_retries: int = Field(default=2, ge=0, le=10)
    fallback_chain: list[FallbackTarget] = Field(
        default_factory=lambda: [
            FallbackTarget(provider_name="deterministic", model_name="deterministic-rule-v1")
        ]
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    """Typed response payload from the AI provider abstraction."""

    content: str
    provider_used: str
    model_used: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    estimated_cost_usd: float = Field(ge=0.0)
    latency_ms: int = Field(ge=0)
    retries_attempted: int = Field(default=0, ge=0)
    fallback_used: bool = False
    attempted_providers: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderListResponse(BaseModel):
    """API response listing registered AI providers and models."""

    default_provider: str
    default_model: str
    providers: list[ProviderModelConfig]
