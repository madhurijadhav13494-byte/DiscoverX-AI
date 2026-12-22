"""Authentication router module alias for identity auth endpoints."""

from app.modules.identity.auth_router import (
    auth_router,
    confirm_password_reset,
    login,
    logout,
    register,
    request_password_reset,
    verify_email,
)

__all__ = [
    "auth_router",
    "confirm_password_reset",
    "login",
    "logout",
    "register",
    "request_password_reset",
    "verify_email",
]
