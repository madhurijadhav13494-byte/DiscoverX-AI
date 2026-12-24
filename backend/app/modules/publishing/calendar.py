from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.social.models import SocialPost
from app.modules.social.schemas import PostRescheduleRequest, PostResponse, PostRetryRequest
from app.modules.social.service import (
    get_post_status,
    list_calendar_posts,
    reschedule_social_post,
    retry_failed_post,
)

calendar_router = APIRouter(prefix="/api/v1/publishing/calendar", tags=["publishing-calendar"])


class CalendarSummaryResponse(BaseModel):
    """Aggregate counts of calendar posts by status and platform."""

    total: int
    failed_count: int
    by_status: dict[str, int] = Field(default_factory=dict)
    by_platform: dict[str, int] = Field(default_factory=dict)


class FailedJobDetailsResponse(BaseModel):
    """Detailed failure diagnostics and retry eligibility for a calendar post."""

    post_id: uuid.UUID
    platform: str
    status: str
    error_message: str | None
    attempt_count: int
    retry_available: bool
    scheduled_for: datetime | None
    platform_response: dict[str, Any] = Field(default_factory=dict)
    compatibility_report: dict[str, Any] = Field(default_factory=dict)


@calendar_router.get("", response_model=list[PostResponse])
def list_calendar_entries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    platform: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[PostResponse]:
    """Return content calendar posts filtered by date range, status, and platform."""
    return list_calendar_posts(
        db,
        workspace_id=context.workspace_id,
        start_at=start_at,
        end_at=end_at,
        status_filter=status_filter,
        platform_filter=platform,
        limit=limit,
    )


@calendar_router.get("/summary", response_model=CalendarSummaryResponse)
def get_calendar_summary_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> CalendarSummaryResponse:
    """Return calendar post counts grouped by status and platform."""
    rows = db.execute(
        select(SocialPost.status, SocialPost.platform).where(
            SocialPost.workspace_id == context.workspace_id
        )
    ).all()
    status_counts = Counter(row[0] for row in rows)
    platform_counts = Counter(row[1] for row in rows)
    return CalendarSummaryResponse(
        total=len(rows),
        failed_count=status_counts.get("failed", 0),
        by_status=dict(status_counts),
        by_platform=dict(platform_counts),
    )


@calendar_router.patch("/{post_id}/reschedule", response_model=PostResponse)
def reschedule_calendar_entry_endpoint(
    post_id: uuid.UUID,
    payload: PostRescheduleRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> PostResponse:
    """Reschedule a draft, scheduled, or failed calendar post to a new date/time."""
    return reschedule_social_post(
        db,
        workspace_id=context.workspace_id,
        post_id=post_id,
        payload=payload,
    )


@calendar_router.get("/{post_id}/failure", response_model=FailedJobDetailsResponse)
def get_failed_calendar_entry_details_endpoint(
    post_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> FailedJobDetailsResponse:
    """Return failure diagnostics and retry availability for a calendar post."""
    post = get_post_status(
        db,
        workspace_id=context.workspace_id,
        post_id=post_id,
    )
    return FailedJobDetailsResponse(
        post_id=post.id,
        platform=post.platform,
        status=post.status,
        error_message=post.error_message,
        attempt_count=post.attempt_count,
        retry_available=post.retry_available,
        scheduled_for=post.scheduled_for,
        platform_response=post.platform_response,
        compatibility_report=post.compatibility_report,
    )


@calendar_router.post("/{post_id}/retry", response_model=PostResponse)
def retry_calendar_entry_endpoint(
    post_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    payload: PostRetryRequest | None = None,
) -> PostResponse:
    """Retry a failed calendar post publish."""
    return retry_failed_post(
        db,
        workspace_id=context.workspace_id,
        post_id=post_id,
        payload=payload or PostRetryRequest(),
        settings=settings,
    )
