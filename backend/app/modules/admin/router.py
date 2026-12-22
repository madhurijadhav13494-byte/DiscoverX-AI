from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthorizationError
from app.db.session import get_db
from app.modules.admin.dependencies import require_platform_admin
from app.modules.admin.schemas import (
    AdminAuditLogItem,
    AdminBootstrapResponse,
    AdminCostMonitoringResponse,
    AdminErrorLogItem,
    AdminIngestionRunItem,
    AdminIntegrationsResponse,
    AdminJobsResponse,
    AdminOverviewResponse,
    AdminSourceItem,
    AdminSourceUpdateRequest,
    AdminUserItem,
    AdminUserUpdateRequest,
    AdminWorkspaceItem,
    AdminWorkspaceUpdateRequest,
)
from app.modules.admin.service import (
    get_admin_cost_monitoring,
    get_admin_integrations,
    get_admin_overview,
    list_admin_audit_logs,
    list_admin_error_logs,
    list_admin_ingestion_runs,
    list_admin_jobs,
    list_admin_sources,
    list_admin_users,
    list_admin_workspaces,
    record_admin_audit,
    update_admin_source,
    update_admin_user,
    update_admin_workspace,
)
from app.modules.identity.dependencies import get_current_user
from app.modules.identity.models import User

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.post("/bootstrap", response_model=AdminBootstrapResponse)
def bootstrap_platform_admin(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AdminBootstrapResponse:
    """Activate platform admin privileges for the current user in development/test environments."""
    if settings.environment not in ("development", "test"):
        raise AuthorizationError("Admin bootstrap is disabled outside development/test")

    if not user.is_superuser:
        user.is_superuser = True
        record_admin_audit(
            db,
            actor=user,
            action="admin.bootstrap",
            target_type="user",
            target_id=str(user.id),
            summary=f"Activated platform admin privileges for {user.email}",
            details={"environment": settings.environment},
        )
        db.commit()
        db.refresh(user)

    return AdminBootstrapResponse(
        user_id=user.id,
        email=user.email,
        is_superuser=user.is_superuser,
    )


@router.get("/overview", response_model=AdminOverviewResponse)
def get_overview_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminOverviewResponse:
    """Return platform-wide admin KPIs."""
    return get_admin_overview(db)


@router.get("/users", response_model=list[AdminUserItem])
def list_users_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AdminUserItem]:
    """List platform users for admin management."""
    return list_admin_users(db, search=search, limit=limit)


@router.patch("/users/{user_id}", response_model=AdminUserItem)
def update_user_endpoint(
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminUserItem:
    """Update a user's active status, superuser role, or display name."""
    return update_admin_user(db, actor=admin, user_id=user_id, payload=payload)


@router.get("/workspaces", response_model=list[AdminWorkspaceItem])
def list_workspaces_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AdminWorkspaceItem]:
    """List all workspaces and their subscription status."""
    return list_admin_workspaces(db, limit=limit)


@router.patch("/workspaces/{workspace_id}", response_model=AdminWorkspaceItem)
def update_workspace_endpoint(
    workspace_id: uuid.UUID,
    payload: AdminWorkspaceUpdateRequest,
    admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminWorkspaceItem:
    """Update workspace activation or subscription plan/status."""
    return update_admin_workspace(db, actor=admin, workspace_id=workspace_id, payload=payload)


@router.get("/sources", response_model=list[AdminSourceItem])
def list_sources_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AdminSourceItem]:
    """List all sources and connector health across workspaces."""
    return list_admin_sources(db, limit=limit)


@router.patch("/sources/{source_id}", response_model=AdminSourceItem)
def update_source_endpoint(
    source_id: uuid.UUID,
    payload: AdminSourceUpdateRequest,
    admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminSourceItem:
    """Toggle source active state or reset connector health."""
    return update_admin_source(db, actor=admin, source_id=source_id, payload=payload)


@router.get("/ingestion-runs", response_model=list[AdminIngestionRunItem])
def list_ingestion_runs_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AdminIngestionRunItem]:
    """List recent ingestion run history across all workspaces."""
    return list_admin_ingestion_runs(db, limit=limit)


@router.get("/jobs", response_model=AdminJobsResponse)
def list_jobs_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=40, ge=1, le=200),
) -> AdminJobsResponse:
    """List research jobs, video jobs, agent runs, and failed jobs."""
    return list_admin_jobs(db, limit=limit)


@router.get("/costs", response_model=AdminCostMonitoringResponse)
def get_costs_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
) -> AdminCostMonitoringResponse:
    """Return AI provider usage and cost monitoring summary."""
    return get_admin_cost_monitoring(db, limit=limit)


@router.get("/integrations", response_model=AdminIntegrationsResponse)
def get_integrations_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=500),
) -> AdminIntegrationsResponse:
    """Return platform integration status across social accounts and connectors."""
    return get_admin_integrations(db, limit=limit)


@router.get("/errors", response_model=list[AdminErrorLogItem])
def list_errors_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AdminErrorLogItem]:
    """List recent platform error logs across ingestion, AI jobs, and publishing."""
    return list_admin_error_logs(db, limit=limit)


@router.get("/audit-logs", response_model=list[AdminAuditLogItem])
def list_audit_logs_endpoint(
    _admin: Annotated[User, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AdminAuditLogItem]:
    """List platform admin audit logs."""
    return list_admin_audit_logs(db, limit=limit)
