from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.content.schemas import (
    ContentProjectCreate,
    ContentProjectResponse,
    ScriptApprovalRequest,
    ScriptGenerateRequest,
    ScriptRegenerateSectionRequest,
    ScriptResponse,
    ScriptTranslateRequest,
    ScriptUpdateRequest,
    ScriptVersionResponse,
)
from app.modules.content.service import (
    approve_script,
    create_content_project,
    generate_script_for_project,
    get_content_project,
    get_script,
    list_content_projects,
    list_script_versions,
    list_scripts,
    regenerate_script_section,
    translate_script,
    update_script,
)
from app.modules.identity.dependencies import get_workspace_context
from app.modules.identity.schemas import AuthContext

router = APIRouter(prefix="/api/v1/content", tags=["content"])


@router.post(
    "/projects",
    response_model=ContentProjectResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_content_project_endpoint(
    payload: ContentProjectCreate,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ContentProjectResponse:
    """Create a content project from an approved research report or manual topic."""
    return create_content_project(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        payload=payload,
    )


@router.get("/projects", response_model=list[ContentProjectResponse])
def list_content_projects_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[ContentProjectResponse]:
    """List content projects in the active workspace."""
    return list_content_projects(db, workspace_id=context.workspace_id, limit=limit)


@router.get("/projects/{project_id}", response_model=ContentProjectResponse)
def get_content_project_endpoint(
    project_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ContentProjectResponse:
    """Get a single content project in the active workspace."""
    return get_content_project(
        db,
        workspace_id=context.workspace_id,
        project_id=project_id,
    )


@router.post(
    "/projects/{project_id}/scripts",
    response_model=ScriptResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_script_endpoint(
    project_id: uuid.UUID,
    payload: ScriptGenerateRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ScriptResponse:
    """Generate a structured script for a content project."""
    return generate_script_for_project(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        project_id=project_id,
        payload=payload,
    )


@router.get("/scripts", response_model=list[ScriptResponse])
def list_scripts_endpoint(
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
    project_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ScriptResponse]:
    """List scripts in the active workspace."""
    return list_scripts(
        db,
        workspace_id=context.workspace_id,
        project_id=project_id,
        limit=limit,
    )


@router.get("/scripts/{script_id}", response_model=ScriptResponse)
def get_script_endpoint(
    script_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ScriptResponse:
    """Get a single script with translation links and current version number."""
    return get_script(db, workspace_id=context.workspace_id, script_id=script_id)


@router.patch("/scripts/{script_id}", response_model=ScriptResponse)
def update_script_endpoint(
    script_id: uuid.UUID,
    payload: ScriptUpdateRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ScriptResponse:
    """Edit script sections and record a new script version."""
    return update_script(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        script_id=script_id,
        payload=payload,
    )


@router.post("/scripts/{script_id}/regenerate", response_model=ScriptResponse)
def regenerate_script_section_endpoint(
    script_id: uuid.UUID,
    payload: ScriptRegenerateSectionRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ScriptResponse:
    """Regenerate a single script section or scene and record a new script version."""
    return regenerate_script_section(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        script_id=script_id,
        payload=payload,
    )


@router.get("/scripts/{script_id}/versions", response_model=list[ScriptVersionResponse])
def list_script_versions_endpoint(
    script_id: uuid.UUID,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> list[ScriptVersionResponse]:
    """Return version history for a script."""
    return list_script_versions(
        db,
        workspace_id=context.workspace_id,
        script_id=script_id,
    )


@router.post(
    "/scripts/{script_id}/translate",
    response_model=ScriptResponse,
    status_code=status.HTTP_201_CREATED,
)
def translate_script_endpoint(
    script_id: uuid.UUID,
    payload: ScriptTranslateRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ScriptResponse:
    """Translate a script into another language and link it to the original."""
    return translate_script(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        script_id=script_id,
        payload=payload,
    )


@router.post("/scripts/{script_id}/approve", response_model=ScriptResponse)
def approve_script_endpoint(
    script_id: uuid.UUID,
    payload: ScriptApprovalRequest,
    context: Annotated[AuthContext, Depends(get_workspace_context)],
    db: Annotated[Session, Depends(get_db)],
) -> ScriptResponse:
    """Approve or reject a script for video production."""
    return approve_script(
        db,
        workspace_id=context.workspace_id,
        user_id=context.user_id,
        script_id=script_id,
        payload=payload,
    )
