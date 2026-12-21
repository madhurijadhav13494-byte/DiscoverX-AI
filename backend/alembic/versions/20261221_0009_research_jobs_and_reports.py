"""research jobs and structured verification reports

Revision ID: 0009_research_jobs_and_reports
Revises: 0008_discovery_interactions
Create Date: 2026-12-21 17:00:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0009_research_jobs_and_reports"
down_revision = "0008_discovery_interactions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_jobs",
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
        sa.Column("discovery_event_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("parent_job_id", sa.Uuid(), nullable=True),
        sa.Column("agent_run_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("focus_prompt", sa.Text(), nullable=True),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("tools_used", sa.JSON(), nullable=False),
        sa.Column("max_steps", sa.Integer(), nullable=False),
        sa.Column("steps_taken", sa.Integer(), nullable=False),
        sa.Column("max_tokens", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("total_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_research_jobs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"],
            ["discovery_events.id"],
            name=op.f("fk_research_jobs_discovery_event_id_discovery_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_user_id"],
            ["users.id"],
            name=op.f("fk_research_jobs_requested_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["parent_job_id"],
            ["research_jobs.id"],
            name=op.f("fk_research_jobs_parent_job_id_research_jobs"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            ["agent_runs.id"],
            name=op.f("fk_research_jobs_agent_run_id_agent_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_jobs")),
    )
    op.create_index(
        op.f("ix_research_jobs_workspace_id"),
        "research_jobs",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_jobs_discovery_event_id"),
        "research_jobs",
        ["discovery_event_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_jobs_requested_by_user_id"),
        "research_jobs",
        ["requested_by_user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_jobs_parent_job_id"),
        "research_jobs",
        ["parent_job_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_jobs_agent_run_id"),
        "research_jobs",
        ["agent_run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_jobs_status"),
        "research_jobs",
        ["status"],
        unique=False,
    )

    op.create_table(
        "research_reports",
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
        sa.Column("research_job_id", sa.Uuid(), nullable=False),
        sa.Column("discovery_event_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("overview", sa.Text(), nullable=False),
        sa.Column("what_happened", sa.Text(), nullable=False),
        sa.Column("why_it_matters", sa.Text(), nullable=False),
        sa.Column("how_it_works", sa.Text(), nullable=False),
        sa.Column("architecture", sa.Text(), nullable=True),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("advantages", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("use_cases", sa.JSON(), nullable=False),
        sa.Column("comparisons", sa.JSON(), nullable=False),
        sa.Column("developer_opportunities", sa.JSON(), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("claims", sa.JSON(), nullable=False),
        sa.Column("unverified_claims", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_research_reports_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["research_job_id"],
            ["research_jobs.id"],
            name=op.f("fk_research_reports_research_job_id_research_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"],
            ["discovery_events.id"],
            name=op.f("fk_research_reports_discovery_event_id_discovery_events"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_reports")),
        sa.UniqueConstraint(
            "research_job_id",
            name=op.f("uq_research_reports_research_job_id"),
        ),
    )
    op.create_index(
        op.f("ix_research_reports_workspace_id"),
        "research_reports",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_research_reports_research_job_id"),
        "research_reports",
        ["research_job_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_research_reports_discovery_event_id"),
        "research_reports",
        ["discovery_event_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_research_reports_discovery_event_id"), table_name="research_reports")
    op.drop_index(op.f("ix_research_reports_research_job_id"), table_name="research_reports")
    op.drop_index(op.f("ix_research_reports_workspace_id"), table_name="research_reports")
    op.drop_table("research_reports")

    op.drop_index(op.f("ix_research_jobs_status"), table_name="research_jobs")
    op.drop_index(op.f("ix_research_jobs_agent_run_id"), table_name="research_jobs")
    op.drop_index(op.f("ix_research_jobs_parent_job_id"), table_name="research_jobs")
    op.drop_index(op.f("ix_research_jobs_requested_by_user_id"), table_name="research_jobs")
    op.drop_index(op.f("ix_research_jobs_discovery_event_id"), table_name="research_jobs")
    op.drop_index(op.f("ix_research_jobs_workspace_id"), table_name="research_jobs")
    op.drop_table("research_jobs")
