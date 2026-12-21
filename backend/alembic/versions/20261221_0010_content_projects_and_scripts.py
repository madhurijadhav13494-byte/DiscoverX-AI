"""content projects, scripts, and script version history

Revision ID: 0010_content_projects_scripts
Revises: 0009_research_jobs_and_reports
Create Date: 2026-12-21 17:15:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010_content_projects_scripts"
down_revision = "0009_research_jobs_and_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("research_report_id", sa.Uuid(), nullable=True),
        sa.Column("discovery_event_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("topic", sa.String(length=512), nullable=False),
        sa.Column("audience", sa.String(length=128), nullable=False),
        sa.Column("language", sa.String(length=64), nullable=False),
        sa.Column("tone", sa.String(length=64), nullable=False),
        sa.Column("video_format", sa.String(length=64), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("platform", sa.String(length=64), nullable=False),
        sa.Column("content_category", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_content_projects_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_content_projects_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["research_report_id"],
            ["research_reports.id"],
            name=op.f("fk_content_projects_research_report_id_research_reports"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"],
            ["discovery_events.id"],
            name=op.f("fk_content_projects_discovery_event_id_discovery_events"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_content_projects")),
    )
    op.create_index(
        op.f("ix_content_projects_workspace_id"),
        "content_projects",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_content_projects_research_report_id"),
        "content_projects",
        ["research_report_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_content_projects_discovery_event_id"),
        "content_projects",
        ["discovery_event_id"],
        unique=False,
    )

    op.create_table(
        "scripts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("content_project_id", sa.Uuid(), nullable=False),
        sa.Column("research_report_id", sa.Uuid(), nullable=True),
        sa.Column("parent_script_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("language", sa.String(length=64), nullable=False),
        sa.Column("tone", sa.String(length=64), nullable=False),
        sa.Column("audience", sa.String(length=128), nullable=False),
        sa.Column("video_format", sa.String(length=64), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("platform", sa.String(length=64), nullable=False),
        sa.Column("content_category", sa.String(length=64), nullable=False),
        sa.Column("is_translation", sa.Boolean(), nullable=False),
        sa.Column("current_version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("hook", sa.Text(), nullable=False),
        sa.Column("introduction", sa.Text(), nullable=False),
        sa.Column("scenes", sa.JSON(), nullable=False),
        sa.Column("visual_instructions", sa.Text(), nullable=False),
        sa.Column("subtitle_text", sa.Text(), nullable=False),
        sa.Column("conclusion", sa.Text(), nullable=False),
        sa.Column("call_to_action", sa.Text(), nullable=False),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_scripts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["content_project_id"],
            ["content_projects.id"],
            name=op.f("fk_scripts_content_project_id_content_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["research_report_id"],
            ["research_reports.id"],
            name=op.f("fk_scripts_research_report_id_research_reports"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["parent_script_id"],
            ["scripts.id"],
            name=op.f("fk_scripts_parent_script_id_scripts"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_scripts_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scripts")),
    )
    op.create_index(op.f("ix_scripts_workspace_id"), "scripts", ["workspace_id"], unique=False)
    op.create_index(
        op.f("ix_scripts_content_project_id"),
        "scripts",
        ["content_project_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_scripts_parent_script_id"),
        "scripts",
        ["parent_script_id"],
        unique=False,
    )

    op.create_table(
        "script_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("script_id", sa.Uuid(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("change_type", sa.String(length=64), nullable=False),
        sa.Column("changed_section", sa.String(length=64), nullable=True),
        sa.Column("change_summary", sa.String(length=512), nullable=True),
        sa.Column("edited_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("language", sa.String(length=64), nullable=False),
        sa.Column("tone", sa.String(length=64), nullable=False),
        sa.Column("hook", sa.Text(), nullable=False),
        sa.Column("introduction", sa.Text(), nullable=False),
        sa.Column("scenes", sa.JSON(), nullable=False),
        sa.Column("visual_instructions", sa.Text(), nullable=False),
        sa.Column("subtitle_text", sa.Text(), nullable=False),
        sa.Column("conclusion", sa.Text(), nullable=False),
        sa.Column("call_to_action", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_script_versions_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["script_id"],
            ["scripts.id"],
            name=op.f("fk_script_versions_script_id_scripts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["edited_by_user_id"],
            ["users.id"],
            name=op.f("fk_script_versions_edited_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_script_versions")),
    )
    op.create_index(
        op.f("ix_script_versions_workspace_id"),
        "script_versions",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_script_versions_script_id"),
        "script_versions",
        ["script_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_script_versions_script_id"), table_name="script_versions")
    op.drop_index(op.f("ix_script_versions_workspace_id"), table_name="script_versions")
    op.drop_table("script_versions")
    op.drop_index(op.f("ix_scripts_parent_script_id"), table_name="scripts")
    op.drop_index(op.f("ix_scripts_content_project_id"), table_name="scripts")
    op.drop_index(op.f("ix_scripts_workspace_id"), table_name="scripts")
    op.drop_table("scripts")
    op.drop_index(op.f("ix_content_projects_discovery_event_id"), table_name="content_projects")
    op.drop_index(op.f("ix_content_projects_research_report_id"), table_name="content_projects")
    op.drop_index(op.f("ix_content_projects_workspace_id"), table_name="content_projects")
    op.drop_table("content_projects")
