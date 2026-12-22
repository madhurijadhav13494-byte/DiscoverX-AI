"""provider usage and research report approval

Revision ID: 0020_provider_usage_approval
Revises: 0019_research_sources_and_claims
Create Date: 2026-12-22 14:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_provider_usage_approval"
down_revision: str | Sequence[str] | None = "0019_research_sources_and_claims"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create provider_usage table and add approval columns to research_reports."""
    op.create_table(
        "provider_usage",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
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
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("research_job_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("agent_run_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "agent_name", sa.String(length=64), nullable=False, server_default="research_agent"
        ),
        sa.Column("provider", sa.String(length=64), nullable=False, server_default="openrouter"),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("retries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fallback_used", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_provider_usage_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["research_job_id"],
            ["research_jobs.id"],
            name=op.f("fk_provider_usage_research_job_id_research_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            ["agent_runs.id"],
            name=op.f("fk_provider_usage_agent_run_id_agent_runs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_provider_usage")),
    )
    op.create_index(op.f("ix_provider_usage_workspace_id"), "provider_usage", ["workspace_id"])
    op.create_index(
        op.f("ix_provider_usage_research_job_id"), "provider_usage", ["research_job_id"]
    )
    op.create_index(op.f("ix_provider_usage_agent_run_id"), "provider_usage", ["agent_run_id"])
    op.create_index(op.f("ix_provider_usage_model_name"), "provider_usage", ["model_name"])
    op.create_index(op.f("ix_provider_usage_status"), "provider_usage", ["status"])

    with op.batch_alter_table("research_reports") as batch_op:
        batch_op.add_column(
            sa.Column(
                "approval_status",
                sa.String(length=32),
                nullable=False,
                server_default="pending",
            )
        )
        batch_op.add_column(sa.Column("approved_by_user_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("approval_notes", sa.Text(), nullable=True))
        batch_op.create_foreign_key(
            op.f("fk_research_reports_approved_by_user_id_users"),
            "users",
            ["approved_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(op.f("ix_research_reports_approval_status"), ["approval_status"])


def downgrade() -> None:
    """Drop approval columns from research_reports and drop provider_usage table."""
    with op.batch_alter_table("research_reports") as batch_op:
        batch_op.drop_index(op.f("ix_research_reports_approval_status"))
        batch_op.drop_constraint(
            op.f("fk_research_reports_approved_by_user_id_users"), type_="foreignkey"
        )
        batch_op.drop_column("approval_notes")
        batch_op.drop_column("approved_at")
        batch_op.drop_column("approved_by_user_id")
        batch_op.drop_column("approval_status")

    op.drop_index(op.f("ix_provider_usage_status"), table_name="provider_usage")
    op.drop_index(op.f("ix_provider_usage_model_name"), table_name="provider_usage")
    op.drop_index(op.f("ix_provider_usage_agent_run_id"), table_name="provider_usage")
    op.drop_index(op.f("ix_provider_usage_research_job_id"), table_name="provider_usage")
    op.drop_index(op.f("ix_provider_usage_workspace_id"), table_name="provider_usage")
    op.drop_table("provider_usage")
