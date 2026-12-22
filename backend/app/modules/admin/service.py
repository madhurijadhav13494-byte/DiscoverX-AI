from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.admin.models import AdminAuditLog
from app.modules.admin.schemas import (
    AdminAuditLogItem,
    AdminConnectorSummaryItem,
    AdminCostMonitoringResponse,
    AdminErrorLogItem,
    AdminIngestionRunItem,
    AdminIntegrationsResponse,
    AdminJobItem,
    AdminJobsResponse,
    AdminOverviewResponse,
    AdminProviderCostSummary,
    AdminSocialIntegrationItem,
    AdminSourceItem,
    AdminSourceUpdateRequest,
    AdminUsageRecordItem,
    AdminUserItem,
    AdminUserUpdateRequest,
    AdminWorkspaceItem,
    AdminWorkspaceUpdateRequest,
)
from app.modules.billing.models import BillingSubscription, BillingUsageRecord
from app.modules.billing.service import PLANS, get_or_create_subscription
from app.modules.discoveries.models import AgentRun
from app.modules.identity.models import User, Workspace, WorkspaceMember
from app.modules.research.models import ResearchJob
from app.modules.social.models import SocialAccount, SocialPost
from app.modules.sources.models import IngestionRun, Source
from app.modules.videos.models import VideoJob


def record_admin_audit(
    db: Session,
    *,
    actor: User,
    action: str,
    target_type: str,
    target_id: str,
    summary: str,
    details: dict[str, Any] | None = None,
) -> AdminAuditLog:
    """Persist an immutable admin audit log entry."""
    entry = AdminAuditLog(
        actor_user_id=actor.id,
        actor_email=actor.email,
        action=action,
        target_type=target_type,
        target_id=target_id,
        summary=summary,
        details_json=details or {},
    )
    db.add(entry)
    db.flush()
    return entry


def get_admin_overview(db: Session) -> AdminOverviewResponse:
    """Aggregate platform-wide counts and health KPIs for the admin overview."""
    users_count = db.scalar(select(func.count(User.id)).where(User.deleted_at.is_(None))) or 0
    active_users_count = (
        db.scalar(
            select(func.count(User.id)).where(
                User.deleted_at.is_(None),
                User.is_active.is_(True),
            )
        )
        or 0
    )
    workspaces_count = (
        db.scalar(select(func.count(Workspace.id)).where(Workspace.deleted_at.is_(None))) or 0
    )
    active_subscriptions_count = (
        db.scalar(
            select(func.count(Workspace.id)).where(
                Workspace.deleted_at.is_(None),
                Workspace.subscription_status == "active",
            )
        )
        or 0
    )
    sources_count = db.scalar(select(func.count(Source.id)).where(Source.deleted_at.is_(None))) or 0
    unhealthy_sources_count = (
        db.scalar(
            select(func.count(Source.id)).where(
                Source.deleted_at.is_(None),
                Source.health_status != "healthy",
            )
        )
        or 0
    )
    failed_research = (
        db.scalar(select(func.count(ResearchJob.id)).where(ResearchJob.status == "failed")) or 0
    )
    failed_videos = (
        db.scalar(select(func.count(VideoJob.id)).where(VideoJob.status == "failed")) or 0
    )
    failed_agents = (
        db.scalar(select(func.count(AgentRun.id)).where(AgentRun.status == "failed")) or 0
    )
    failed_runs = (
        db.scalar(select(func.count(IngestionRun.id)).where(IngestionRun.status == "failed")) or 0
    )
    failed_posts = (
        db.scalar(select(func.count(SocialPost.id)).where(SocialPost.status == "failed")) or 0
    )
    total_ai_cost_usd = float(
        db.scalar(select(func.coalesce(func.sum(BillingUsageRecord.estimated_cost_usd), 0.0)))
        or 0.0
    )
    audit_logs_count = db.scalar(select(func.count(AdminAuditLog.id))) or 0

    return AdminOverviewResponse(
        users_count=int(users_count),
        active_users_count=int(active_users_count),
        workspaces_count=int(workspaces_count),
        active_subscriptions_count=int(active_subscriptions_count),
        sources_count=int(sources_count),
        unhealthy_sources_count=int(unhealthy_sources_count),
        failed_jobs_count=int(
            failed_research + failed_videos + failed_agents + failed_runs + failed_posts
        ),
        total_ai_cost_usd=round(total_ai_cost_usd, 6),
        audit_logs_count=int(audit_logs_count),
    )


def list_admin_users(
    db: Session, *, search: str | None = None, limit: int = 100
) -> list[AdminUserItem]:
    """List platform users with workspace membership counts."""
    stmt = (
        select(User).where(User.deleted_at.is_(None)).order_by(User.created_at.desc()).limit(limit)
    )
    if search:
        pattern = f"%{search.strip()}%"
        stmt = (
            select(User)
            .where(
                User.deleted_at.is_(None),
                (User.email.ilike(pattern) | User.full_name.ilike(pattern)),
            )
            .order_by(User.created_at.desc())
            .limit(limit)
        )
    users = list(db.scalars(stmt).all())
    if not users:
        return []

    ws_counts_rows = db.execute(
        select(WorkspaceMember.user_id, func.count(WorkspaceMember.id))
        .where(WorkspaceMember.deleted_at.is_(None), WorkspaceMember.status == "active")
        .group_by(WorkspaceMember.user_id)
    ).all()
    ws_counts = {row[0]: int(row[1]) for row in ws_counts_rows}

    return [
        AdminUserItem(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            is_active=u.is_active,
            is_superuser=u.is_superuser,
            is_verified=u.is_verified,
            workspace_count=ws_counts.get(u.id, 0),
            created_at=u.created_at,
        )
        for u in users
    ]


def update_admin_user(
    db: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
) -> AdminUserItem:
    """Update a user's active status, superuser flag, or full name and record an audit log."""
    target = db.scalar(select(User).where(User.id == user_id, User.deleted_at.is_(None)))
    if target is None:
        raise NotFoundError("User not found")

    changes: dict[str, Any] = {}
    if payload.is_active is not None and payload.is_active != target.is_active:
        target.is_active = payload.is_active
        changes["is_active"] = payload.is_active
    if payload.is_superuser is not None and payload.is_superuser != target.is_superuser:
        target.is_superuser = payload.is_superuser
        changes["is_superuser"] = payload.is_superuser
    if payload.full_name is not None and payload.full_name.strip() != target.full_name:
        target.full_name = payload.full_name.strip()
        changes["full_name"] = target.full_name

    record_admin_audit(
        db,
        actor=actor,
        action="user.update",
        target_type="user",
        target_id=str(target.id),
        summary=f"Updated user {target.email}: {', '.join(changes.keys()) or 'no changes'}",
        details=changes,
    )
    db.commit()
    db.refresh(target)

    ws_count = (
        db.scalar(
            select(func.count(WorkspaceMember.id)).where(
                WorkspaceMember.user_id == target.id,
                WorkspaceMember.deleted_at.is_(None),
                WorkspaceMember.status == "active",
            )
        )
        or 0
    )
    return AdminUserItem(
        id=target.id,
        email=target.email,
        full_name=target.full_name,
        is_active=target.is_active,
        is_superuser=target.is_superuser,
        is_verified=target.is_verified,
        workspace_count=int(ws_count),
        created_at=target.created_at,
    )


def list_admin_workspaces(db: Session, *, limit: int = 100) -> list[AdminWorkspaceItem]:
    """List all workspaces with owner email, member counts, and subscription usage."""
    workspaces = list(
        db.scalars(
            select(Workspace)
            .where(Workspace.deleted_at.is_(None))
            .order_by(Workspace.created_at.desc())
            .limit(limit)
        ).all()
    )
    if not workspaces:
        return []

    owner_ids = {ws.owner_id for ws in workspaces}
    owners = {u.id: u.email for u in db.scalars(select(User).where(User.id.in_(owner_ids))).all()}
    member_counts = {
        row[0]: int(row[1])
        for row in db.execute(
            select(WorkspaceMember.workspace_id, func.count(WorkspaceMember.id))
            .where(WorkspaceMember.deleted_at.is_(None), WorkspaceMember.status == "active")
            .group_by(WorkspaceMember.workspace_id)
        ).all()
    }
    billing_subs = {sub.workspace_id: sub for sub in db.scalars(select(BillingSubscription)).all()}

    items: list[AdminWorkspaceItem] = []
    for ws in workspaces:
        sub = billing_subs.get(ws.id)
        default_limit = int(PLANS.get(ws.subscription_plan, PLANS["free"])["monthly_credit_limit"])
        items.append(
            AdminWorkspaceItem(
                id=ws.id,
                name=ws.name,
                slug=ws.slug,
                owner_id=ws.owner_id,
                owner_email=owners.get(ws.owner_id),
                is_active=ws.is_active,
                member_count=member_counts.get(ws.id, 0),
                subscription_plan=ws.subscription_plan,
                subscription_status=ws.subscription_status,
                monthly_credit_limit=sub.monthly_credit_limit if sub else default_limit,
                credits_used=sub.credits_used if sub else 0,
                created_at=ws.created_at,
            )
        )
    return items


def update_admin_workspace(
    db: Session,
    *,
    actor: User,
    workspace_id: uuid.UUID,
    payload: AdminWorkspaceUpdateRequest,
) -> AdminWorkspaceItem:
    """Update workspace activation and subscription plan/status/credits with audit logging."""
    ws = db.scalar(
        select(Workspace).where(Workspace.id == workspace_id, Workspace.deleted_at.is_(None))
    )
    if ws is None:
        raise NotFoundError("Workspace not found")

    now = datetime.now(UTC)
    changes: dict[str, Any] = {}
    if payload.is_active is not None and payload.is_active != ws.is_active:
        ws.is_active = payload.is_active
        changes["is_active"] = payload.is_active

    sub = get_or_create_subscription(db, ws.id)
    if payload.subscription_plan is not None:
        ws.subscription_plan = payload.subscription_plan
        ws.subscription_updated_at = now
        sub.plan_id = payload.subscription_plan
        if payload.monthly_credit_limit is None:
            sub.monthly_credit_limit = int(
                PLANS.get(payload.subscription_plan, PLANS["free"])["monthly_credit_limit"]
            )
        changes["subscription_plan"] = payload.subscription_plan

    if payload.subscription_status is not None:
        ws.subscription_status = payload.subscription_status
        ws.subscription_updated_at = now
        sub.status = payload.subscription_status
        changes["subscription_status"] = payload.subscription_status

    if payload.monthly_credit_limit is not None:
        sub.monthly_credit_limit = payload.monthly_credit_limit
        changes["monthly_credit_limit"] = payload.monthly_credit_limit

    record_admin_audit(
        db,
        actor=actor,
        action="workspace.update",
        target_type="workspace",
        target_id=str(ws.id),
        summary=f"Updated workspace {ws.name}: {', '.join(changes.keys()) or 'no changes'}",
        details=changes,
    )
    db.commit()
    db.refresh(ws)
    db.refresh(sub)

    owner_email = db.scalar(select(User.email).where(User.id == ws.owner_id))
    member_count = (
        db.scalar(
            select(func.count(WorkspaceMember.id)).where(
                WorkspaceMember.workspace_id == ws.id,
                WorkspaceMember.deleted_at.is_(None),
                WorkspaceMember.status == "active",
            )
        )
        or 0
    )
    return AdminWorkspaceItem(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        owner_id=ws.owner_id,
        owner_email=owner_email,
        is_active=ws.is_active,
        member_count=int(member_count),
        subscription_plan=ws.subscription_plan,
        subscription_status=ws.subscription_status,
        monthly_credit_limit=sub.monthly_credit_limit,
        credits_used=sub.credits_used,
        created_at=ws.created_at,
    )


def list_admin_sources(db: Session, *, limit: int = 100) -> list[AdminSourceItem]:
    """List all registered sources and connector health across workspaces."""
    rows = db.execute(
        select(Source, Workspace.name)
        .join(Workspace, Workspace.id == Source.workspace_id)
        .where(Source.deleted_at.is_(None))
        .order_by(Source.created_at.desc())
        .limit(limit)
    ).all()

    return [
        AdminSourceItem(
            id=src.id,
            workspace_id=src.workspace_id,
            workspace_name=ws_name,
            name=src.name,
            connector_type=src.connector_type,
            endpoint_url=src.endpoint_url,
            is_active=src.is_active,
            health_status=src.health_status,
            verification_status=src.verification_status,
            consecutive_failures=src.consecutive_failures,
            total_failures=src.total_failures,
            last_error=src.last_error,
            last_polled_at=src.last_polled_at,
            last_success_at=src.last_success_at,
            last_failure_at=src.last_failure_at,
        )
        for src, ws_name in rows
    ]


def update_admin_source(
    db: Session,
    *,
    actor: User,
    source_id: uuid.UUID,
    payload: AdminSourceUpdateRequest,
) -> AdminSourceItem:
    """Enable/disable a source or reset its connector health state."""
    src = db.scalar(select(Source).where(Source.id == source_id, Source.deleted_at.is_(None)))
    if src is None:
        raise NotFoundError("Source not found")

    changes: dict[str, Any] = {}
    if payload.is_active is not None and payload.is_active != src.is_active:
        src.is_active = payload.is_active
        changes["is_active"] = payload.is_active
    if payload.reset_health:
        src.health_status = "healthy"
        src.consecutive_failures = 0
        src.retry_count = 0
        src.next_retry_at = None
        src.last_error = None
        changes["reset_health"] = True

    record_admin_audit(
        db,
        actor=actor,
        action="source.update",
        target_type="source",
        target_id=str(src.id),
        summary=f"Updated source {src.name}: {', '.join(changes.keys()) or 'no changes'}",
        details=changes,
    )
    db.commit()
    db.refresh(src)

    ws_name = db.scalar(select(Workspace.name).where(Workspace.id == src.workspace_id)) or ""
    return AdminSourceItem(
        id=src.id,
        workspace_id=src.workspace_id,
        workspace_name=ws_name,
        name=src.name,
        connector_type=src.connector_type,
        endpoint_url=src.endpoint_url,
        is_active=src.is_active,
        health_status=src.health_status,
        verification_status=src.verification_status,
        consecutive_failures=src.consecutive_failures,
        total_failures=src.total_failures,
        last_error=src.last_error,
        last_polled_at=src.last_polled_at,
        last_success_at=src.last_success_at,
        last_failure_at=src.last_failure_at,
    )


def list_admin_ingestion_runs(db: Session, *, limit: int = 50) -> list[AdminIngestionRunItem]:
    """List recent source ingestion runs across all workspaces."""
    rows = db.execute(
        select(IngestionRun, Source.name)
        .join(Source, Source.id == IngestionRun.source_id)
        .order_by(IngestionRun.started_at.desc())
        .limit(limit)
    ).all()

    return [
        AdminIngestionRunItem(
            id=run.id,
            workspace_id=run.workspace_id,
            source_id=run.source_id,
            source_name=src_name,
            status=run.status,
            outcome=run.outcome,
            fetched_count=run.fetched_count,
            new_count=run.new_count,
            duplicate_count=run.duplicate_count,
            retry_count=run.retry_count,
            error_message=run.error_message,
            started_at=run.started_at,
            completed_at=run.completed_at,
        )
        for run, src_name in rows
    ]


def list_admin_jobs(db: Session, *, limit: int = 40) -> AdminJobsResponse:
    """List research jobs, video jobs, agent runs, and failed jobs across workspaces."""
    research_rows = list(
        db.scalars(select(ResearchJob).order_by(ResearchJob.created_at.desc()).limit(limit)).all()
    )
    video_rows = list(
        db.scalars(select(VideoJob).order_by(VideoJob.created_at.desc()).limit(limit)).all()
    )
    agent_rows = list(
        db.scalars(select(AgentRun).order_by(AgentRun.created_at.desc()).limit(limit)).all()
    )
    failed_posts = list(
        db.scalars(
            select(SocialPost)
            .where(SocialPost.status == "failed")
            .order_by(SocialPost.updated_at.desc())
            .limit(limit)
        ).all()
    )

    research_items = [
        AdminJobItem(
            id=j.id,
            job_type="research",
            workspace_id=j.workspace_id,
            title_or_name=j.focus_prompt or f"Research {str(j.id)[:8]}",
            status=j.status,
            model_or_provider=j.model_name,
            estimated_cost_usd=float(j.estimated_cost_usd),
            error_message=j.error_message,
            created_at=j.created_at,
            completed_at=j.completed_at,
        )
        for j in research_rows
    ]
    video_items = [
        AdminJobItem(
            id=j.id,
            job_type="video",
            workspace_id=j.workspace_id,
            title_or_name=j.title,
            status=j.status,
            model_or_provider=f"{j.render_provider} ({j.model_name})",
            estimated_cost_usd=float(j.estimated_cost_usd),
            error_message=j.error_message,
            created_at=j.created_at,
            completed_at=j.completed_at,
        )
        for j in video_rows
    ]
    agent_items = [
        AdminJobItem(
            id=j.id,
            job_type="agent",
            workspace_id=j.workspace_id,
            title_or_name=j.agent_name,
            status=j.status,
            model_or_provider=j.model_name,
            estimated_cost_usd=float(j.estimated_cost_usd),
            error_message=j.error_message,
            created_at=j.created_at,
            completed_at=j.completed_at,
        )
        for j in agent_rows
    ]
    social_failed_items = [
        AdminJobItem(
            id=p.id,
            job_type="social_publish",
            workspace_id=p.workspace_id,
            title_or_name=f"{p.platform} post {str(p.id)[:8]}",
            status=p.status,
            model_or_provider=p.platform,
            estimated_cost_usd=0.0,
            error_message=p.error_message,
            created_at=p.created_at,
            completed_at=p.published_at,
        )
        for p in failed_posts
    ]

    failed_jobs = [
        item
        for item in [*research_items, *video_items, *agent_items, *social_failed_items]
        if item.status == "failed" or item.error_message
    ]
    failed_jobs.sort(key=lambda item: item.created_at, reverse=True)

    return AdminJobsResponse(
        research_jobs=research_items,
        video_jobs=video_items,
        agent_runs=agent_items,
        failed_jobs=failed_jobs[:limit],
    )


def get_admin_cost_monitoring(db: Session, *, limit: int = 50) -> AdminCostMonitoringResponse:
    """Aggregate AI provider usage, token counts, credits, and USD costs."""
    grouped_rows = db.execute(
        select(
            BillingUsageRecord.model_name,
            BillingUsageRecord.operation_type,
            func.count(BillingUsageRecord.id),
            func.coalesce(func.sum(BillingUsageRecord.input_tokens), 0),
            func.coalesce(func.sum(BillingUsageRecord.output_tokens), 0),
            func.coalesce(func.sum(BillingUsageRecord.credits_charged), 0),
            func.coalesce(func.sum(BillingUsageRecord.estimated_cost_usd), 0.0),
        )
        .group_by(
            BillingUsageRecord.model_name,
            BillingUsageRecord.operation_type,
        )
        .order_by(func.sum(BillingUsageRecord.estimated_cost_usd).desc())
    ).all()

    by_model = [
        AdminProviderCostSummary(
            model_name=str(row[0] or "unknown"),
            operation_type=str(row[1]),
            usage_count=int(row[2]),
            input_tokens=int(row[3]),
            output_tokens=int(row[4]),
            credits_charged=int(row[5]),
            estimated_cost_usd=round(float(row[6]), 6),
        )
        for row in grouped_rows
    ]

    recent = list(
        db.scalars(
            select(BillingUsageRecord).order_by(BillingUsageRecord.created_at.desc()).limit(limit)
        ).all()
    )
    recent_records = [
        AdminUsageRecordItem(
            id=r.id,
            workspace_id=r.workspace_id,
            operation_type=r.operation_type,
            model_name=r.model_name,
            input_tokens=r.input_tokens,
            output_tokens=r.output_tokens,
            credits_charged=r.credits_charged,
            estimated_cost_usd=round(float(r.estimated_cost_usd), 6),
            created_at=r.created_at,
        )
        for r in recent
    ]

    return AdminCostMonitoringResponse(
        total_estimated_cost_usd=round(sum(m.estimated_cost_usd for m in by_model), 6),
        total_credits_charged=sum(m.credits_charged for m in by_model),
        total_input_tokens=sum(m.input_tokens for m in by_model),
        total_output_tokens=sum(m.output_tokens for m in by_model),
        by_model=by_model,
        recent_records=recent_records,
    )


def get_admin_integrations(db: Session, *, limit: int = 100) -> AdminIntegrationsResponse:
    """Return platform integration status for connected social accounts and source connectors."""
    accounts = list(
        db.scalars(
            select(SocialAccount).order_by(SocialAccount.created_at.desc()).limit(limit)
        ).all()
    )
    social_items = [
        AdminSocialIntegrationItem(
            id=a.id,
            workspace_id=a.workspace_id,
            platform=a.platform,
            account_handle=a.account_handle,
            display_name=a.display_name,
            status=a.status,
            official_api_name=a.official_api_name,
            token_expires_at=a.token_expires_at,
            last_refreshed_at=a.last_refreshed_at,
        )
        for a in accounts
    ]

    sources = list(db.scalars(select(Source).where(Source.deleted_at.is_(None))).all())
    by_type: dict[str, list[Source]] = {}
    for src in sources:
        by_type.setdefault(src.connector_type, []).append(src)

    connector_summaries = [
        AdminConnectorSummaryItem(
            connector_type=ctype,
            total_sources=len(group),
            active_sources=sum(1 for s in group if s.is_active),
            healthy_sources=sum(1 for s in group if s.health_status == "healthy"),
            degraded_or_failing_sources=sum(1 for s in group if s.health_status != "healthy"),
        )
        for ctype, group in sorted(by_type.items())
    ]

    return AdminIntegrationsResponse(
        social_accounts=social_items,
        connector_summaries=connector_summaries,
    )


def list_admin_error_logs(db: Session, *, limit: int = 50) -> list[AdminErrorLogItem]:
    """Aggregate recent error logs across ingestion, sources, AI jobs, and social posts."""
    entries: list[AdminErrorLogItem] = []

    for run in db.scalars(
        select(IngestionRun)
        .where((IngestionRun.status == "failed") | IngestionRun.error_message.is_not(None))
        .order_by(IngestionRun.started_at.desc())
        .limit(limit)
    ).all():
        if run.error_message:
            entries.append(
                AdminErrorLogItem(
                    source_kind="ingestion_run",
                    source_id=str(run.id),
                    workspace_id=str(run.workspace_id),
                    title=f"Ingestion run {str(run.id)[:8]} ({run.outcome})",
                    error_message=run.error_message,
                    occurred_at=run.completed_at or run.started_at,
                )
            )

    for src in db.scalars(
        select(Source)
        .where(Source.deleted_at.is_(None), Source.last_error.is_not(None))
        .order_by(Source.updated_at.desc())
        .limit(limit)
    ).all():
        if src.last_error:
            entries.append(
                AdminErrorLogItem(
                    source_kind="source_connector",
                    source_id=str(src.id),
                    workspace_id=str(src.workspace_id),
                    title=f"Source {src.name} ({src.health_status})",
                    error_message=src.last_error,
                    occurred_at=src.last_failure_at or src.updated_at,
                )
            )

    for rj in db.scalars(
        select(ResearchJob)
        .where((ResearchJob.status == "failed") | ResearchJob.error_message.is_not(None))
        .order_by(ResearchJob.created_at.desc())
        .limit(limit)
    ).all():
        if rj.error_message:
            entries.append(
                AdminErrorLogItem(
                    source_kind="research_job",
                    source_id=str(rj.id),
                    workspace_id=str(rj.workspace_id),
                    title=rj.focus_prompt or f"Research job {str(rj.id)[:8]}",
                    error_message=rj.error_message,
                    occurred_at=rj.completed_at or rj.created_at,
                )
            )

    for vj in db.scalars(
        select(VideoJob)
        .where((VideoJob.status == "failed") | VideoJob.error_message.is_not(None))
        .order_by(VideoJob.created_at.desc())
        .limit(limit)
    ).all():
        if vj.error_message:
            entries.append(
                AdminErrorLogItem(
                    source_kind="video_job",
                    source_id=str(vj.id),
                    workspace_id=str(vj.workspace_id),
                    title=vj.title,
                    error_message=vj.error_message,
                    occurred_at=vj.completed_at or vj.created_at,
                )
            )

    for sp in db.scalars(
        select(SocialPost)
        .where((SocialPost.status == "failed") | SocialPost.error_message.is_not(None))
        .order_by(SocialPost.updated_at.desc())
        .limit(limit)
    ).all():
        if sp.error_message:
            entries.append(
                AdminErrorLogItem(
                    source_kind="social_post",
                    source_id=str(sp.id),
                    workspace_id=str(sp.workspace_id),
                    title=f"{sp.platform} publish {str(sp.id)[:8]}",
                    error_message=sp.error_message,
                    occurred_at=sp.last_attempt_at or sp.updated_at,
                )
            )

    entries.sort(key=lambda e: e.occurred_at, reverse=True)
    return entries[:limit]


def list_admin_audit_logs(db: Session, *, limit: int = 100) -> list[AdminAuditLogItem]:
    """List recent platform admin audit log entries."""
    logs = list(
        db.scalars(
            select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc()).limit(limit)
        ).all()
    )
    return [
        AdminAuditLogItem(
            id=entry.id,
            actor_user_id=entry.actor_user_id,
            actor_email=entry.actor_email,
            action=entry.action,
            target_type=entry.target_type,
            target_id=entry.target_id,
            summary=entry.summary,
            details_json=entry.details_json,
            created_at=entry.created_at,
        )
        for entry in logs
    ]
