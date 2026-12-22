"""research sources and claims tables

Revision ID: 0019_research_sources_and_claims
Revises: 0018_discovery_event_tables
Create Date: 2026-12-22 13:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_research_sources_and_claims"
down_revision: str | Sequence[str] | None = "0018_discovery_event_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create research_sources and research_claims tables."""
    op.create_table(
        "research_sources",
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
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("research_report_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("research_job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("discovery_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False, server_default=""),
        sa.Column("publisher", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("source_type", sa.String(length=64), nullable=False, server_default="reference"),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="unverified",
        ),
        sa.Column("credibility_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("snippet", sa.Text(), nullable=False, server_default=""),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_research_sources_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["research_report_id"],
            ["research_reports.id"],
            name=op.f("fk_research_sources_research_report_id_research_reports"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["research_job_id"],
            ["research_jobs.id"],
            name=op.f("fk_research_sources_research_job_id_research_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"],
            ["discovery_events.id"],
            name=op.f("fk_research_sources_discovery_event_id_discovery_events"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_sources")),
    )
    op.create_index(op.f("ix_research_sources_workspace_id"), "research_sources", ["workspace_id"])
    op.create_index(
        op.f("ix_research_sources_research_report_id"),
        "research_sources",
        ["research_report_id"],
    )
    op.create_index(
        op.f("ix_research_sources_research_job_id"),
        "research_sources",
        ["research_job_id"],
    )
    op.create_index(
        op.f("ix_research_sources_discovery_event_id"),
        "research_sources",
        ["discovery_event_id"],
    )

    op.create_table(
        "research_claims",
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
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("research_report_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("research_job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("discovery_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="unverified",
        ),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("supporting_source_ids", sa.JSON(), nullable=False),
        sa.Column("evidence_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_research_claims_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["research_report_id"],
            ["research_reports.id"],
            name=op.f("fk_research_claims_research_report_id_research_reports"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["research_job_id"],
            ["research_jobs.id"],
            name=op.f("fk_research_claims_research_job_id_research_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"],
            ["discovery_events.id"],
            name=op.f("fk_research_claims_discovery_event_id_discovery_events"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_claims")),
    )
    op.create_index(op.f("ix_research_claims_workspace_id"), "research_claims", ["workspace_id"])
    op.create_index(
        op.f("ix_research_claims_research_report_id"),
        "research_claims",
        ["research_report_id"],
    )
    op.create_index(
        op.f("ix_research_claims_research_job_id"),
        "research_claims",
        ["research_job_id"],
    )
    op.create_index(
        op.f("ix_research_claims_discovery_event_id"),
        "research_claims",
        ["discovery_event_id"],
    )
    op.create_index(
        op.f("ix_research_claims_verification_status"),
        "research_claims",
        ["verification_status"],
    )


def downgrade() -> None:
    """Drop research_claims and research_sources tables."""
    op.drop_index(op.f("ix_research_claims_verification_status"), table_name="research_claims")
    op.drop_index(op.f("ix_research_claims_discovery_event_id"), table_name="research_claims")
    op.drop_index(op.f("ix_research_claims_research_job_id"), table_name="research_claims")
    op.drop_index(op.f("ix_research_claims_research_report_id"), table_name="research_claims")
    op.drop_index(op.f("ix_research_claims_workspace_id"), table_name="research_claims")
    op.drop_table("research_claims")

    op.drop_index(op.f("ix_research_sources_discovery_event_id"), table_name="research_sources")
    op.drop_index(op.f("ix_research_sources_research_job_id"), table_name="research_sources")
    op.drop_index(op.f("ix_research_sources_research_report_id"), table_name="research_sources")
    op.drop_index(op.f("ix_research_sources_workspace_id"), table_name="research_sources")
    op.drop_table("research_sources")
