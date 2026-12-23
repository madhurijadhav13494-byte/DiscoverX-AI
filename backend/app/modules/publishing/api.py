from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext
from app.modules.social.schemas import (
    PostApprovePublishRequest,
    PostRescheduleRequest,
    PostResponse,
    PostRetryRequest,
    PostScheduleRequest,
)
from app.modules.social.service import (
    approve_and_publish_post,
    get_post_status,
    list_calendar_posts,
    list_posts_history,
    reschedule_social_post,
    retry_failed_post,
    schedule_social_post,
)

publishing_router = APIRouter(prefix="/api/v1/publishing", tags=["publishing"])


@publishing_router.post(
    "/schedule",
    response_model=PostResponse,
    status_code=status.HTTP_201_CREATED,
)
def schedule_publishing_post_endpoint(
    payload: PostScheduleRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> PostResponse:
    """Prepare a platform-specific post via the Publishing Agent and require approval."""
    return schedule_social_post(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        payload=payload,
    )


@publishing_router.post("/{post_id}/publish", response_model=PostResponse)
def publish_publishing_post_endpoint(
    post_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    payload: PostApprovePublishRequest | None = None,
) -> PostResponse:
    """Explicitly approve and publish a prepared post to the connected platform."""
    return approve_and_publish_post(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        post_id=post_id,
        payload=payload or PostApprovePublishRequest(),
        settings=settings,
    )


@publishing_router.post("/{post_id}/retry", response_model=PostResponse)
def retry_publishing_post_endpoint(
    post_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    payload: PostRetryRequest | None = None,
) -> PostResponse:
    """Retry a failed post publish."""
    return retry_failed_post(
        db,
        workspace_id=context.workspace_id,
        post_id=post_id,
        payload=payload or PostRetryRequest(),
        settings=settings,
    )


@publishing_router.patch("/{post_id}/reschedule", response_model=PostResponse)
def reschedule_publishing_post_endpoint(
    post_id: uuid.UUID,
    payload: PostRescheduleRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> PostResponse:
    """Reschedule a draft, scheduled, or failed post to a new date/time."""
    return reschedule_social_post(
        db,
        workspace_id=context.workspace_id,
        post_id=post_id,
        payload=payload,
    )


@publishing_router.get("/calendar", response_model=list[PostResponse])
def list_publishing_calendar_endpoint(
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


@publishing_router.get("/history", response_model=list[PostResponse])
def list_publishing_history_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    platform: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[PostResponse]:
    """Return publishing history with platform responses and retry availability."""
    return list_posts_history(
        db,
        workspace_id=context.workspace_id,
        status_filter=status_filter,
        platform_filter=platform,
        limit=limit,
    )


@publishing_router.get("/{post_id}/status", response_model=PostResponse)
def get_publishing_post_status_endpoint(
    post_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> PostResponse:
    """Return status, platform response, and retry availability for a single post."""
    return get_post_status(
        db,
        workspace_id=context.workspace_id,
        post_id=post_id,
    )
