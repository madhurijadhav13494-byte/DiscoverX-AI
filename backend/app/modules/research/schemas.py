from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResearchRequest(BaseModel):
    """Payload to start a background research job for a discovery."""

    discovery_event_id: uuid.UUID
    focus_prompt: str | None = Field(default=None, max_length=1000)
    parent_job_id: uuid.UUID | None = None
    model_name: str = Field(default="research-verifier-v1", max_length=100)


class FollowUpResearchRequest(BaseModel):
    """Payload to request additional research on an existing job or report."""

    focus_prompt: str = Field(min_length=3, max_length=1000)
    model_name: str = Field(default="research-verifier-v1", max_length=100)


class ClaimCitation(BaseModel):
    """Source citation backing a research claim."""

    source_title: str
    source_url: str | None = None
    publisher: str | None = None
    published_at: datetime | None = None
    excerpt: str


class ResearchClaimItem(BaseModel):
    """Individual claim with epistemic type, verification status, and citations."""

    id: str
    section: str
    statement: str
    claim_type: Literal["verified_fact", "interpretation", "uncertain"]
    verification_status: Literal["verified", "partially_verified", "unverified"]
    citations: list[ClaimCitation] = Field(default_factory=list)
    confidence_note: str


class ResearchSourceItem(BaseModel):
    """Collected source or documentation entry used in the research report."""

    title: str
    url: str | None = None
    publisher: str | None = None
    published_at: datetime | None = None
    source_type: Literal["primary_announcement", "supporting_source", "documentation"]
    verification_status: Literal["verified", "partially_verified", "unverified"]


class TechnologyComparisonItem(BaseModel):
    """Comparison against a related technology or workspace discovery."""

    name: str
    category: str
    relationship: str
    key_differences: list[str] = Field(default_factory=list)
    reference_discovery_id: uuid.UUID | None = None


class ResearchJobStatusResponse(BaseModel):
    """Observability status for a background research job."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    discovery_event_id: uuid.UUID
    parent_job_id: uuid.UUID | None = None
    agent_run_id: uuid.UUID | None = None
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    focus_prompt: str | None = None
    model_name: str
    tools_used: list[str] = Field(default_factory=list)
    max_steps: int
    steps_taken: int
    max_tokens: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    duration_ms: int
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    report_id: uuid.UUID | None = None


class ResearchReportResponse(BaseModel):
    """Structured research report with verified claims, citations, and unverified callouts."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    workspace_id: uuid.UUID
    research_job_id: uuid.UUID
    discovery_event_id: uuid.UUID
    title: str
    overview: str
    what_happened: str
    why_it_matters: str
    how_it_works: str
    architecture: str | None = None
    features: list[str] = Field(default_factory=list)
    advantages: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    use_cases: list[str] = Field(default_factory=list)
    comparisons: list[TechnologyComparisonItem] = Field(default_factory=list)
    developer_opportunities: list[str] = Field(default_factory=list)
    sources: list[ResearchSourceItem] = Field(default_factory=list)
    claims: list[ResearchClaimItem] = Field(default_factory=list)
    unverified_claims: list[ResearchClaimItem] = Field(default_factory=list)
    approval_status: Literal["pending", "approved", "rejected", "changes_requested"] = "pending"
    approved_by_user_id: uuid.UUID | None = None
    approved_at: datetime | None = None
    approval_notes: str | None = None
    created_at: datetime
    updated_at: datetime


class ResearchReportApprovalRequest(BaseModel):
    """Payload to approve, reject, or request changes on a research report."""

    decision: Literal["approved", "rejected", "changes_requested"] = "approved"
    notes: str | None = Field(default=None, max_length=1000)
