from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.identity.dependencies import get_current_user
from app.modules.identity.models import User
from app.modules.identity.schemas import (
    IdentityMeResponse,
    PreferencesUpdateRequest,
    ProfileUpdateRequest,
    UserPreferencesResponse,
)
from app.modules.identity.service import (
    apply_preferences_update,
    apply_profile_update,
    build_identity_me_response,
    build_user_preferences_response,
)

users_router = APIRouter(prefix="/api/v1/users", tags=["users"])


def _resolve_scope(request: Request) -> tuple:
    workspace_id = getattr(request.state, "workspace_id", None) or getattr(
        request.state, "token_workspace_id", None
    )
    session_id = getattr(request.state, "session_id", None)
    return workspace_id, session_id


@users_router.get("/me", response_model=IdentityMeResponse)
def get_users_me(
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IdentityMeResponse:
    """Return the authenticated user's profile and active workspace context."""
    workspace_id, session_id = _resolve_scope(request)
    return build_identity_me_response(
        db,
        user,
        workspace_id=workspace_id,
        session_id=session_id,
    )


@users_router.patch("/me", response_model=IdentityMeResponse)
def patch_users_me(
    payload: ProfileUpdateRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IdentityMeResponse:
    """Update the authenticated user's profile fields."""
    user = apply_profile_update(db, user, payload)
    workspace_id, session_id = _resolve_scope(request)
    return build_identity_me_response(
        db,
        user,
        workspace_id=workspace_id,
        session_id=session_id,
    )


@users_router.get("/me/preferences", response_model=UserPreferencesResponse)
def get_users_me_preferences(
    user: Annotated[User, Depends(get_current_user)],
) -> UserPreferencesResponse:
    """Return the authenticated user's preferences."""
    return build_user_preferences_response(user)


@users_router.patch("/me/preferences", response_model=IdentityMeResponse)
def patch_users_me_preferences(
    payload: PreferencesUpdateRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IdentityMeResponse:
    """Update and persist validated user preferences."""
    user = apply_preferences_update(db, user, payload)
    workspace_id, session_id = _resolve_scope(request)
    return build_identity_me_response(
        db,
        user,
        workspace_id=workspace_id,
        session_id=session_id,
    )
