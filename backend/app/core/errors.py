from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar
from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

CORRELATION_ID_HEADER = "X-Correlation-ID"
REQUEST_ID_HEADER = "X-Request-ID"

_correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)

logger = logging.getLogger(__name__)


def get_correlation_id() -> str | None:
    """Return the active request correlation ID from contextvars."""
    return _correlation_id_var.get()


def set_correlation_id(correlation_id: str | None):
    """Set the active request correlation ID in contextvars and return the reset token."""
    return _correlation_id_var.set(correlation_id)


def reset_correlation_id(token: Any) -> None:
    """Reset the active request correlation ID contextvar using its token."""
    _correlation_id_var.reset(token)


class AppError(Exception):
    """Base structured application error carrying HTTP status, error code, and details."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "INTERNAL_SERVER_ERROR"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details


class BadRequestError(AppError):
    """400 Bad Request structured error."""

    status_code = status.HTTP_400_BAD_REQUEST
    code = "BAD_REQUEST"


class AuthenticationError(AppError):
    """401 Unauthorized structured error."""

    status_code = status.HTTP_401_UNAUTHORIZED
    code = "AUTH_UNAUTHORIZED"


class AuthorizationError(AppError):
    """403 Forbidden structured error."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "AUTH_FORBIDDEN"


class TenantIsolationError(AppError):
    """403 Forbidden error raised when a tenant/workspace scope is missing or violated."""

    status_code = status.HTTP_403_FORBIDDEN
    code = "TENANT_ISOLATION_VIOLATION"


class NotFoundError(AppError):
    """404 Not Found structured error."""

    status_code = status.HTTP_404_NOT_FOUND
    code = "RESOURCE_NOT_FOUND"


class ConflictError(AppError):
    """409 Conflict structured error."""

    status_code = status.HTTP_409_CONFLICT
    code = "RESOURCE_CONFLICT"


def build_error_payload(
    *,
    code: str,
    message: str,
    correlation_id: str | None = None,
    details: Any = None,
) -> dict[str, Any]:
    """Build a consistent structured JSON error envelope."""
    error_body: dict[str, Any] = {
        "code": code,
        "message": message,
        "correlation_id": correlation_id or get_correlation_id(),
    }
    if details is not None:
        error_body["details"] = details
    return {"error": error_body}


def _resolve_correlation_id(request: Request) -> str:
    header_value = (
        request.headers.get(CORRELATION_ID_HEADER) or request.headers.get(REQUEST_ID_HEADER) or ""
    ).strip()
    return header_value or uuid.uuid4().hex


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Attach a correlation ID to each request/response and contextvar."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        correlation_id = _resolve_correlation_id(request)
        token = set_correlation_id(correlation_id)
        request.state.correlation_id = correlation_id
        try:
            response = await call_next(request)
        finally:
            reset_correlation_id(token)
        response.headers[CORRELATION_ID_HEADER] = correlation_id
        return response


def _error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
) -> JSONResponse:
    correlation_id = getattr(request.state, "correlation_id", None) or get_correlation_id()
    headers = {CORRELATION_ID_HEADER: correlation_id} if correlation_id else None
    return JSONResponse(
        status_code=status_code,
        content=build_error_payload(
            code=code,
            message=message,
            correlation_id=correlation_id,
            details=details,
        ),
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register structured JSON exception handlers on the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "HTTP error"
        details = None if isinstance(exc.detail, str) else exc.detail
        return _error_response(
            request,
            status_code=exc.status_code,
            code=f"HTTP_{exc.status_code}",
            message=message,
            details=details,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            request,
            status_code=422,
            code="VALIDATION_ERROR",
            message="Request validation failed",
            details={"errors": jsonable_encoder(exc.errors())},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled application error", exc_info=exc)
        return _error_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred",
        )
