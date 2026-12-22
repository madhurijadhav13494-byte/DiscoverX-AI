from app.modules.identity.auth_router import auth_router
from app.modules.identity.dependencies import (
    get_current_user,
    get_workspace_context,
    require_permissions,
    require_roles,
)
from app.modules.identity.models import (
    DEFAULT_ROLE_PERMISSIONS,
    AuthToken,
    Role,
    User,
    UserSession,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
)
from app.modules.identity.router import router as identity_router
from app.modules.identity.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    seed_default_roles,
    verify_password,
)
from app.modules.identity.tenant import (
    WORKSPACE_ID_HEADER,
    TenantContextMiddleware,
    get_current_workspace_id,
    require_workspace_scope,
    scope_query_to_workspace,
)
from app.modules.identity.users import users_router
from app.modules.identity.workspaces import workspaces_router

__all__ = [
    "AuthToken",
    "DEFAULT_ROLE_PERMISSIONS",
    "Role",
    "TenantContextMiddleware",
    "User",
    "UserSession",
    "WORKSPACE_ID_HEADER",
    "Workspace",
    "WorkspaceInvitation",
    "WorkspaceMember",
    "auth_router",
    "create_access_token",
    "decode_access_token",
    "get_current_user",
    "get_current_workspace_id",
    "get_workspace_context",
    "hash_password",
    "identity_router",
    "require_permissions",
    "require_roles",
    "require_workspace_scope",
    "scope_query_to_workspace",
    "seed_default_roles",
    "users_router",
    "verify_password",
    "workspaces_router",
]
