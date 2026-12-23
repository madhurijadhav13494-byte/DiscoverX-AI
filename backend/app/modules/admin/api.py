"""Admin API endpoints module."""

from app.modules.admin.router import (
    bootstrap_platform_admin,
    get_costs_endpoint,
    get_integrations_endpoint,
    get_overview_endpoint,
    list_audit_logs_endpoint,
    list_errors_endpoint,
    list_ingestion_runs_endpoint,
    list_jobs_endpoint,
    list_sources_endpoint,
    list_users_endpoint,
    list_workspaces_endpoint,
    router,
    update_source_endpoint,
    update_user_endpoint,
    update_workspace_endpoint,
)

__all__ = [
    "bootstrap_platform_admin",
    "get_costs_endpoint",
    "get_integrations_endpoint",
    "get_overview_endpoint",
    "list_audit_logs_endpoint",
    "list_errors_endpoint",
    "list_ingestion_runs_endpoint",
    "list_jobs_endpoint",
    "list_sources_endpoint",
    "list_users_endpoint",
    "list_workspaces_endpoint",
    "router",
    "update_source_endpoint",
    "update_user_endpoint",
    "update_workspace_endpoint",
]
