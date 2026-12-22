from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.core.errors import AuthorizationError
from app.modules.identity.dependencies import get_current_user
from app.modules.identity.models import User


def require_platform_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Require an authenticated platform administrator (is_superuser=True)."""
    if not user.is_superuser:
        raise AuthorizationError(
            "Platform admin privileges required",
            details={"user_id": str(user.id)},
        )
    return user
