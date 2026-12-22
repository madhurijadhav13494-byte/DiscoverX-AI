from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.admin.models import AdminAuditLog
from app.modules.admin.schemas import AdminAuditLogItem
from app.modules.identity.models import User


def record_audit_event(
    db: Session,
    *,
    actor: User | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_email: str = "",
    action: str,
    target_type: str,
    target_id: str,
    summary: str,
    details: dict[str, Any] | None = None,
) -> AdminAuditLog:
    """Persist an immutable audit log entry for administrative or security-sensitive actions."""
    resolved_user_id = actor.id if actor is not None else actor_user_id
    resolved_email = actor.email if actor is not None else actor_email
    entry = AdminAuditLog(
        actor_user_id=resolved_user_id,
        actor_email=resolved_email,
        action=action,
        target_type=target_type,
        target_id=target_id,
        summary=summary,
        details_json=details or {},
    )
    db.add(entry)
    db.flush()
    return entry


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
    return record_audit_event(
        db,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        summary=summary,
        details=details,
    )


def query_audit_logs(
    db: Session,
    *,
    action: str | None = None,
    target_type: str | None = None,
    actor_user_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[AdminAuditLogItem]:
    """Query immutable audit log entries with optional action, target_type, and actor filters."""
    stmt = select(AdminAuditLog)
    if action is not None:
        stmt = stmt.where(AdminAuditLog.action == action)
    if target_type is not None:
        stmt = stmt.where(AdminAuditLog.target_type == target_type)
    if actor_user_id is not None:
        stmt = stmt.where(AdminAuditLog.actor_user_id == actor_user_id)

    logs = list(db.scalars(stmt.order_by(AdminAuditLog.created_at.desc()).limit(limit)).all())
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


def list_admin_audit_logs(db: Session, *, limit: int = 100) -> list[AdminAuditLogItem]:
    """List recent platform admin audit log entries."""
    return query_audit_logs(db, limit=limit)
