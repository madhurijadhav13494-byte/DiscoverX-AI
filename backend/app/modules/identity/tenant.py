from __future__ import annotations

import uuid
from contextvars import ContextVar
from typing import Any, TypeVar

from fastapi.responses import JSONResponse
from sqlalchemy import Select
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import Settings, get_settings
from app.core.errors import (
    CORRELATION_ID_HEADER,
    BadRequestError,
    TenantIsolationError,
    build_error_payload,
    get_correlation_id,
)
from app.modules.identity.security import decode_access_token

WORKSPACE_ID_HEADER = "X-Workspace-ID"

_current_workspace_id: ContextVar[uuid.UUID | None] = ContextVar(
    "current_workspace_id", default=None
)

TModel = TypeVar("TModel")


def get_current_workspace_id() -> uuid.UUID | None:
    """Return the active workspace UUID from contextvars, if set."""
    return _current_workspace_id.get()


def set_current_workspace_id(workspace_id: uuid.UUID | None) -> Any:
    """Set the active workspace UUID in contextvars and return the reset token."""
    return _current_workspace_id.set(workspace_id)


def reset_current_workspace_id(token: Any) -> None:
    """Reset the active workspace UUID contextvar using its token."""
    _current_workspace_id.reset(token)


def require_workspace_scope(workspace_id: uuid.UUID | None = None) -> uuid.UUID:
    """Resolve and require a non-null workspace UUID for tenant-isolated queries."""
    resolved = workspace_id or get_current_workspace_id()
    if resolved is None:
        raise TenantIsolationError("Workspace scope is required for tenant-isolated query")
    return resolved


def scope_query_to_workspace(
    stmt: Select[tuple[TModel]],
    model: type[TModel],
    workspace_id: uuid.UUID | None = None,
) -> Select[tuple[TModel]]:
    """Enforce workspace_id isolation (and soft-delete filter when present) on a SELECT."""
    resolved_workspace_id = require_workspace_scope(workspace_id)
    workspace_col = getattr(model, "workspace_id", None)
    if workspace_col is None:
        raise TenantIsolationError(f"Model {model.__name__} does not define a workspace_id column")
    scoped = stmt.where(workspace_col == resolved_workspace_id)
    deleted_col = getattr(model, "deleted_at", None)
    if deleted_col is not None:
        scoped = scoped.where(deleted_col.is_(None))
    return scoped


def _parse_workspace_uuid(raw_value: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw_value)
    except ValueError as exc:
        raise BadRequestError(
            "Invalid X-Workspace-ID header; expected a valid UUID",
            details={"header": WORKSPACE_ID_HEADER},
        ) from exc


class TenantContextMiddleware(BaseHTTPMiddleware):
    """Extract active workspace context from header or JWT and bind it to the request."""

    def __init__(self, app: Any, settings: Settings | None = None) -> None:
        super().__init__(app)
        self._settings = settings

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        workspace_id: uuid.UUID | None = None
        raw_header = (request.headers.get(WORKSPACE_ID_HEADER) or "").strip()

        if raw_header:
            try:
                workspace_id = _parse_workspace_uuid(raw_header)
            except BadRequestError as exc:
                correlation_id = (
                    getattr(request.state, "correlation_id", None) or get_correlation_id()
                )
                headers = {CORRELATION_ID_HEADER: correlation_id} if correlation_id else None
                return JSONResponse(
                    status_code=exc.status_code,
                    content=build_error_payload(
                        code=exc.code,
                        message=exc.message,
                        correlation_id=correlation_id,
                        details=exc.details,
                    ),
                    headers=headers,
                )
        else:
            auth_header = (request.headers.get("Authorization") or "").strip()
            if auth_header.lower().startswith("bearer "):
                token = auth_header[7:].strip()
                if token:
                    try:
                        cfg = self._settings or get_settings()
                        payload = decode_access_token(token, settings=cfg)
                        workspace_id = payload.workspace_id
                    except Exception:
                        workspace_id = None

        request.state.workspace_id = workspace_id
        token_ctx = set_current_workspace_id(workspace_id)
        try:
            return await call_next(request)
        finally:
            reset_current_workspace_id(token_ctx)
