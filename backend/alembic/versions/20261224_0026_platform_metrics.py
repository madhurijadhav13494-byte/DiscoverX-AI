"""platform_metrics table for connected platform API ingestion

Revision ID: 0025_platform_metrics
Revises: 0024_publishing_tables
Create Date: 2026-12-24 09:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_platform_metrics"
down_revision: str | Sequence[str] | None = "0025_personalization_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create platform_metrics table if not already present."""
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("platform_metrics"):
        return

    op.create_table(
        "platform_metrics",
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
        sa.Column("social_post_id", sa.Uuid(), nullable=False),
        sa.Column("social_account_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("external_post_id", sa.String(length=256), nullable=True),
        sa.Column("metric_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("views", sa.Integer(), nullable=True),
        sa.Column("likes", sa.Integer(), nullable=True),
        sa.Column("comments", sa.Integer(), nullable=True),
        sa.Column("shares", sa.Integer(), nullable=True),
        sa.Column("impressions", sa.Integer(), nullable=True),
        sa.Column("watch_time_seconds", sa.Integer(), nullable=True),
        sa.Column("engagement_rate", sa.Float(), nullable=True),
        sa.Column("api_source", sa.String(length=128), nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_platform_metrics_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["social_post_id"],
            ["social_posts.id"],
            name=op.f("fk_platform_metrics_social_post_id_social_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["social_account_id"],
            ["social_accounts.id"],
            name=op.f("fk_platform_metrics_social_account_id_social_accounts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_metrics")),
    )
    op.create_index(
        op.f("ix_platform_metrics_workspace_id"),
        "platform_metrics",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_platform_metrics_social_post_id"),
        "platform_metrics",
        ["social_post_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_platform_metrics_social_account_id"),
        "platform_metrics",
        ["social_account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_platform_metrics_platform"),
        "platform_metrics",
        ["platform"],
        unique=False,
    )
    op.create_index(
        op.f("ix_platform_metrics_external_post_id"),
        "platform_metrics",
        ["external_post_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_platform_metrics_metric_date"),
        "platform_metrics",
        ["metric_date"],
        unique=False,
    )


def downgrade() -> None:
    """Drop platform_metrics table."""
    op.drop_table("platform_metrics")
