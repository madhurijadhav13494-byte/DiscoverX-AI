"""analytics post metric snapshots

Revision ID: 0013_analytics_metrics
Revises: 0012_social_accounts_and_posts
Create Date: 2026-12-21 19:30:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013_analytics_metrics"
down_revision = "0012_social_accounts_and_posts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "post_metrics_snapshots",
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
        sa.Column("video_job_id", sa.Uuid(), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("topic", sa.String(length=512), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("views", sa.Integer(), nullable=True),
        sa.Column("likes", sa.Integer(), nullable=True),
        sa.Column("comments", sa.Integer(), nullable=True),
        sa.Column("shares", sa.Integer(), nullable=True),
        sa.Column("watch_time_seconds", sa.Integer(), nullable=True),
        sa.Column("engagement_rate", sa.Float(), nullable=True),
        sa.Column("unavailable_metrics", sa.JSON(), nullable=False),
        sa.Column("raw_payload", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_post_metrics_snapshots_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["social_post_id"],
            ["social_posts.id"],
            name=op.f("fk_post_metrics_snapshots_social_post_id_social_posts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["social_account_id"],
            ["social_accounts.id"],
            name=op.f("fk_post_metrics_snapshots_social_account_id_social_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_job_id"],
            ["video_jobs.id"],
            name=op.f("fk_post_metrics_snapshots_video_job_id_video_jobs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_post_metrics_snapshots")),
    )
    op.create_index(
        op.f("ix_post_metrics_snapshots_workspace_id"),
        "post_metrics_snapshots",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_post_metrics_snapshots_social_post_id"),
        "post_metrics_snapshots",
        ["social_post_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_post_metrics_snapshots_social_account_id"),
        "post_metrics_snapshots",
        ["social_account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_post_metrics_snapshots_video_job_id"),
        "post_metrics_snapshots",
        ["video_job_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_post_metrics_snapshots_platform"),
        "post_metrics_snapshots",
        ["platform"],
        unique=False,
    )
    op.create_index(
        op.f("ix_post_metrics_snapshots_topic"),
        "post_metrics_snapshots",
        ["topic"],
        unique=False,
    )
    op.create_index(
        op.f("ix_post_metrics_snapshots_collected_at"),
        "post_metrics_snapshots",
        ["collected_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_post_metrics_snapshots_collected_at"),
        table_name="post_metrics_snapshots",
    )
    op.drop_index(op.f("ix_post_metrics_snapshots_topic"), table_name="post_metrics_snapshots")
    op.drop_index(op.f("ix_post_metrics_snapshots_platform"), table_name="post_metrics_snapshots")
    op.drop_index(
        op.f("ix_post_metrics_snapshots_video_job_id"),
        table_name="post_metrics_snapshots",
    )
    op.drop_index(
        op.f("ix_post_metrics_snapshots_social_account_id"), table_name="post_metrics_snapshots"
    )
    op.drop_index(
        op.f("ix_post_metrics_snapshots_social_post_id"), table_name="post_metrics_snapshots"
    )
    op.drop_index(
        op.f("ix_post_metrics_snapshots_workspace_id"),
        table_name="post_metrics_snapshots",
    )
    op.drop_table("post_metrics_snapshots")
