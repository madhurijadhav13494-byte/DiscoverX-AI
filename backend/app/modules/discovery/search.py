from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.discoveries.schemas import DiscoverySearchResponse, SearchSuggestionsResponse
from app.modules.discoveries.service import get_search_suggestions, search_discoveries
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext

router = APIRouter(prefix="/api/v1/search", tags=["search"])
search_router = router


@router.get("/suggestions", response_model=SearchSuggestionsResponse)
def search_suggestions_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=20)] = 8,
) -> SearchSuggestionsResponse:
    """Return autocomplete suggestions for a partial discovery search query."""
    return get_search_suggestions(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        query=q,
        limit=limit,
    )


@router.get("", response_model=DiscoverySearchResponse)
def search_discoveries_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[str, Query(max_length=200)] = "",
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    category: Annotated[str | None, Query()] = None,
    include_dismissed: Annotated[bool, Query()] = False,
) -> DiscoverySearchResponse:
    """Search discovery events by query string with personalization-aware ranking."""
    return search_discoveries(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        query=q,
        cursor=cursor,
        limit=limit,
        category=category,
        include_dismissed=include_dismissed,
    )
