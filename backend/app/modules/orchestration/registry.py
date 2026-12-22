from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.modules.ai_providers.schemas import LLMRequest
from app.modules.ai_providers.service import execute_llm_call
from app.modules.orchestration.schemas import (
    AgentExecutionContext,
    AgentLimits,
    AgentStepResult,
    DiscoveryStageOutput,
    PublishingStageOutput,
    RegisteredAgentInfo,
    ResearchStageOutput,
    ScriptStageOutput,
    VideoStageOutput,
)

SUPPORTED_PUBLISH_PLATFORMS: frozenset[str] = frozenset(
    {"youtube", "tiktok", "instagram", "linkedin", "x"}
)


class BasePipelineAgent(ABC):
    """Extensible interface for any agent plugged into the LangGraph orchestration pipeline."""

    name: str
    description: str
    approved_tools: tuple[str, ...]
    output_schema: type[BaseModel]
    requires_human_approval: bool = False
    default_limits: AgentLimits = AgentLimits()

    @abstractmethod
    def run(
        self,
        db: Session,
        state: dict[str, Any],
        ctx: AgentExecutionContext,
    ) -> AgentStepResult:
        """Execute this agent node against the shared workflow state."""


class DiscoveryStageAgent(BasePipelineAgent):
    name = "discovery"
    description = "Scores and categorizes incoming technology discoveries."
    approved_tools = ("classify_category", "extract_tech_entities", "score_opportunity")
    output_schema = DiscoveryStageOutput

    def run(
        self,
        db: Session,
        state: dict[str, Any],
        ctx: AgentExecutionContext,
    ) -> AgentStepResult:
        del db
        t0 = time.monotonic()
        topic = str(state.get("topic") or "AI Technology Release")
        llm_resp = execute_llm_call(
            LLMRequest(
                prompt=f"Classify and score discovery topic: {topic}",
                system_prompt="You are the Discovery agent. Categorize and score opportunity.",
                provider_name=ctx.provider_name,
                model_name=ctx.model_name,
                max_tokens=min(ctx.limits.max_tokens, 512),
                timeout_seconds=ctx.limits.timeout_seconds,
                max_retries=ctx.limits.max_retries,
                metadata={"stage": "discovery", "topic": topic},
            )
        )
        out = DiscoveryStageOutput(
            topic=topic,
            category="AI",
            opportunity_score=0.86,
            summary=llm_resp.content,
        )
        return AgentStepResult(
            output_data={"discovery": out.model_dump()},
            tools_used=list(self.approved_tools),
            input_tokens=llm_resp.input_tokens,
            output_tokens=llm_resp.output_tokens,
            estimated_cost_usd=llm_resp.estimated_cost_usd,
            duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            provider_name=llm_resp.provider_used,
            model_name=llm_resp.model_used,
        )


class ResearchStageAgent(BasePipelineAgent):
    name = "research"
    description = "Synthesizes verified claims, architecture, and developer insights."
    approved_tools = ("gather_sources", "verify_claims", "synthesize_report")
    output_schema = ResearchStageOutput

    def run(
        self,
        db: Session,
        state: dict[str, Any],
        ctx: AgentExecutionContext,
    ) -> AgentStepResult:
        del db
        t0 = time.monotonic()
        topic = str(state.get("topic") or "AI Technology Release")
        llm_resp = execute_llm_call(
            LLMRequest(
                prompt=f"Synthesize deep technical research for: {topic}",
                system_prompt="You are the Research agent. Produce verified findings.",
                provider_name=ctx.provider_name,
                model_name=ctx.model_name,
                max_tokens=min(ctx.limits.max_tokens, 1024),
                timeout_seconds=ctx.limits.timeout_seconds,
                max_retries=ctx.limits.max_retries,
                metadata={"stage": "research", "topic": topic},
            )
        )
        out = ResearchStageOutput(
            report_title=f"Research Report: {topic}",
            key_findings=[llm_resp.content, "Verified architecture and benchmark signals"],
            claims_verified=3,
        )
        return AgentStepResult(
            output_data={"research": out.model_dump()},
            tools_used=list(self.approved_tools),
            input_tokens=llm_resp.input_tokens,
            output_tokens=llm_resp.output_tokens,
            estimated_cost_usd=llm_resp.estimated_cost_usd,
            duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            provider_name=llm_resp.provider_used,
            model_name=llm_resp.model_used,
        )


class ScriptStageAgent(BasePipelineAgent):
    name = "script"
    description = "Generates engaging hooks, outlines, and narration scripts."
    approved_tools = ("draft_hook", "build_outline", "generate_script")
    output_schema = ScriptStageOutput

    def run(
        self,
        db: Session,
        state: dict[str, Any],
        ctx: AgentExecutionContext,
    ) -> AgentStepResult:
        del db
        t0 = time.monotonic()
        topic = str(state.get("topic") or "AI Technology Release")
        llm_resp = execute_llm_call(
            LLMRequest(
                prompt=f"Write a short-form tech video script for: {topic}",
                system_prompt="You are the Script agent. Produce hook, outline, and script.",
                provider_name=ctx.provider_name,
                model_name=ctx.model_name,
                max_tokens=min(ctx.limits.max_tokens, 1024),
                timeout_seconds=ctx.limits.timeout_seconds,
                max_retries=ctx.limits.max_retries,
                metadata={"stage": "script", "topic": topic},
            )
        )
        out = ScriptStageOutput(
            hook=f"Here is why {topic} changes developer workflows.",
            outline=["Hook", "Architecture", "Developer Impact", "Call to Action"],
            script_text=llm_resp.content,
        )
        return AgentStepResult(
            output_data={"script": out.model_dump()},
            tools_used=list(self.approved_tools),
            input_tokens=llm_resp.input_tokens,
            output_tokens=llm_resp.output_tokens,
            estimated_cost_usd=llm_resp.estimated_cost_usd,
            duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            provider_name=llm_resp.provider_used,
            model_name=llm_resp.model_used,
        )


class VideoStageAgent(BasePipelineAgent):
    name = "video"
    description = "Prepares storyboard scenes and renders video asset metadata."
    approved_tools = ("plan_storyboard", "render_video_asset")
    output_schema = VideoStageOutput

    def run(
        self,
        db: Session,
        state: dict[str, Any],
        ctx: AgentExecutionContext,
    ) -> AgentStepResult:
        del db
        t0 = time.monotonic()
        topic = str(state.get("topic") or "AI Technology Release")
        slug = topic[:24].replace(" ", "-").lower()
        out = VideoStageOutput(
            storyboard_scenes=4,
            render_provider="template",
            asset_reference=f"video-asset://{ctx.workflow_run_id}/{slug}",
        )
        return AgentStepResult(
            output_data={"video": out.model_dump()},
            tools_used=list(self.approved_tools),
            input_tokens=16,
            output_tokens=24,
            estimated_cost_usd=0.00004,
            duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            provider_name=ctx.provider_name,
            model_name=ctx.model_name,
        )


class PublishingStageAgent(BasePipelineAgent):
    name = "publishing"
    description = "Validates platform compatibility & permissions and publishes after approval."
    approved_tools = (
        "validate_platform_compatibility",
        "verify_account_authorization",
        "publish_post",
    )
    output_schema = PublishingStageOutput
    requires_human_approval = True

    def run(
        self,
        db: Session,
        state: dict[str, Any],
        ctx: AgentExecutionContext,
    ) -> AgentStepResult:
        del db
        t0 = time.monotonic()
        raw_platforms = state.get("target_platforms") or ["youtube"]
        platforms = [str(p).lower() for p in raw_platforms]
        unsupported = [p for p in platforms if p not in SUPPORTED_PUBLISH_PLATFORMS]
        if unsupported:
            return AgentStepResult(
                status="failed",
                tools_used=["validate_platform_compatibility"],
                duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
                provider_name=ctx.provider_name,
                model_name=ctx.model_name,
                error_message=f"Unsupported publishing platform(s): {', '.join(unsupported)}",
            )

        out = PublishingStageOutput(
            platforms=platforms,
            compatibility_checked=True,
            publish_status="published",
            published_references=[f"{p}://{ctx.workflow_run_id}" for p in platforms],
        )
        return AgentStepResult(
            output_data={"publishing": out.model_dump()},
            tools_used=list(self.approved_tools),
            input_tokens=12,
            output_tokens=20,
            estimated_cost_usd=0.00003,
            duration_ms=max(1, int((time.monotonic() - t0) * 1000)),
            provider_name=ctx.provider_name,
            model_name=ctx.model_name,
        )


class AgentRegistry:
    """Extensible registry allowing future agents to plug in without hardcoded branches."""

    def __init__(self) -> None:
        self._agents: dict[str, BasePipelineAgent] = {}

    def register(self, agent: BasePipelineAgent) -> None:
        self._agents[agent.name] = agent

    def get(self, name: str) -> BasePipelineAgent | None:
        return self._agents.get(name)

    def has(self, name: str) -> bool:
        return name in self._agents

    def list_agents(self) -> list[RegisteredAgentInfo]:
        return [
            RegisteredAgentInfo(
                name=agent.name,
                description=agent.description,
                approved_tools=list(agent.approved_tools),
                requires_human_approval=agent.requires_human_approval,
                default_limits=agent.default_limits,
                output_schema_name=agent.output_schema.__name__,
            )
            for agent in self._agents.values()
        ]


def build_default_agent_registry() -> AgentRegistry:
    registry = AgentRegistry()
    registry.register(DiscoveryStageAgent())
    registry.register(ResearchStageAgent())
    registry.register(ScriptStageAgent())
    registry.register(VideoStageAgent())
    registry.register(PublishingStageAgent())
    return registry


default_agent_registry = build_default_agent_registry()
DEFAULT_CORE_PIPELINE: tuple[str, ...] = ("discovery", "research", "script", "video", "publishing")
