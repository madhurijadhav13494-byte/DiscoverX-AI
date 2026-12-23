"""publishing tables: social_accounts, scheduled_posts, publishing_jobs, publishing_logs

Revision ID: 0024_publishing_tables
Revises: 0023_media_assets_gen_videos
Create Date: 2026-12-22 15:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_publishing_tables"
down_revision: str | Sequence[str] | None = "0023_media_assets_gen_videos"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create scheduled_posts, publishing_jobs, and publishing_logs tables."""
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("social_accounts"):
        op.create_table(
            "social_accounts",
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
            sa.Column("connected_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("platform", sa.String(length=32), nullable=False),
            sa.Column("external_account_id", sa.String(length=256), nullable=False),
            sa.Column("account_handle", sa.String(length=256), nullable=False),
            sa.Column("display_name", sa.String(length=256), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("granted_scopes", sa.JSON(), nullable=False),
            sa.Column("official_api_name", sa.String(length=128), nullable=False),
            sa.Column("supported_capabilities", sa.JSON(), nullable=False),
            sa.Column("access_token_encrypted", sa.Text(), nullable=True),
            sa.Column("refresh_token_encrypted", sa.Text(), nullable=True),
            sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("disconnected_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name=op.f("fk_social_accounts_workspace_id_workspaces"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["connected_by_user_id"],
                ["users.id"],
                name=op.f("fk_social_accounts_connected_by_user_id_users"),
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_social_accounts")),
        )
        op.create_index(
            op.f("ix_social_accounts_workspace_id"),
            "social_accounts",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_social_accounts_platform"), "social_accounts", ["platform"], unique=False
        )
        op.create_index(
            op.f("ix_social_accounts_status"), "social_accounts", ["status"], unique=False
        )

    if not inspector.has_table("scheduled_posts"):
        op.create_table(
            "scheduled_posts",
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
            sa.Column("video_job_id", sa.Uuid(), nullable=False),
            sa.Column("social_account_id", sa.Uuid(), nullable=False),
            sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("approved_by_user_id", sa.Uuid(), nullable=True),
            sa.Column("platform", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("approval_status", sa.String(length=32), nullable=False),
            sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=True),
            sa.Column("caption", sa.Text(), nullable=False),
            sa.Column("hashtags", sa.JSON(), nullable=False),
            sa.Column("thumbnail_config", sa.JSON(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name=op.f("fk_scheduled_posts_workspace_id_workspaces"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["video_job_id"],
                ["video_jobs.id"],
                name=op.f("fk_scheduled_posts_video_job_id_video_jobs"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["social_account_id"],
                ["social_accounts.id"],
                name=op.f("fk_scheduled_posts_social_account_id_social_accounts"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["created_by_user_id"],
                ["users.id"],
                name=op.f("fk_scheduled_posts_created_by_user_id_users"),
                ondelete="SET NULL",
            ),
            sa.ForeignKeyConstraint(
                ["approved_by_user_id"],
                ["users.id"],
                name=op.f("fk_scheduled_posts_approved_by_user_id_users"),
                ondelete="SET NULL",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_scheduled_posts")),
        )
        op.create_index(
            op.f("ix_scheduled_posts_workspace_id"),
            "scheduled_posts",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_scheduled_posts_social_account_id"),
            "scheduled_posts",
            ["social_account_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_scheduled_posts_status"), "scheduled_posts", ["status"], unique=False
        )
        op.create_index(
            op.f("ix_scheduled_posts_scheduled_for"),
            "scheduled_posts",
            ["scheduled_for"],
            unique=False,
        )

    if not inspector.has_table("publishing_jobs"):
        op.create_table(
            "publishing_jobs",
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
            sa.Column("scheduled_post_id", sa.Uuid(), nullable=False),
            sa.Column("social_account_id", sa.Uuid(), nullable=False),
            sa.Column("platform", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("attempt_number", sa.Integer(), nullable=False),
            sa.Column("celery_task_id", sa.String(length=128), nullable=True),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("platform_post_id", sa.String(length=256), nullable=True),
            sa.Column("platform_post_url", sa.String(length=512), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name=op.f("fk_publishing_jobs_workspace_id_workspaces"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["scheduled_post_id"],
                ["scheduled_posts.id"],
                name=op.f("fk_publishing_jobs_scheduled_post_id_scheduled_posts"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["social_account_id"],
                ["social_accounts.id"],
                name=op.f("fk_publishing_jobs_social_account_id_social_accounts"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_publishing_jobs")),
        )
        op.create_index(
            op.f("ix_publishing_jobs_workspace_id"),
            "publishing_jobs",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_publishing_jobs_scheduled_post_id"),
            "publishing_jobs",
            ["scheduled_post_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_publishing_jobs_status"), "publishing_jobs", ["status"], unique=False
        )

    if not inspector.has_table("publishing_logs"):
        op.create_table(
            "publishing_logs",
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
            sa.Column("publishing_job_id", sa.Uuid(), nullable=False),
            sa.Column("scheduled_post_id", sa.Uuid(), nullable=False),
            sa.Column("level", sa.String(length=16), nullable=False),
            sa.Column("event_type", sa.String(length=64), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("details_json", sa.JSON(), nullable=False),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name=op.f("fk_publishing_logs_workspace_id_workspaces"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["publishing_job_id"],
                ["publishing_jobs.id"],
                name=op.f("fk_publishing_logs_publishing_job_id_publishing_jobs"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["scheduled_post_id"],
                ["scheduled_posts.id"],
                name=op.f("fk_publishing_logs_scheduled_post_id_scheduled_posts"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_publishing_logs")),
        )
        op.create_index(
            op.f("ix_publishing_logs_workspace_id"),
            "publishing_logs",
            ["workspace_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_publishing_logs_publishing_job_id"),
            "publishing_logs",
            ["publishing_job_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_publishing_logs_scheduled_post_id"),
            "publishing_logs",
            ["scheduled_post_id"],
            unique=False,
        )


def downgrade() -> None:
    """Drop publishing_logs, publishing_jobs, and scheduled_posts."""
    op.drop_index(op.f("ix_publishing_logs_scheduled_post_id"), table_name="publishing_logs")
    op.drop_index(op.f("ix_publishing_logs_publishing_job_id"), table_name="publishing_logs")
    op.drop_index(op.f("ix_publishing_logs_workspace_id"), table_name="publishing_logs")
    op.drop_table("publishing_logs")

    op.drop_index(op.f("ix_publishing_jobs_status"), table_name="publishing_jobs")
    op.drop_index(op.f("ix_publishing_jobs_scheduled_post_id"), table_name="publishing_jobs")
    op.drop_index(op.f("ix_publishing_jobs_workspace_id"), table_name="publishing_jobs")
    op.drop_table("publishing_jobs")

    op.drop_index(op.f("ix_scheduled_posts_scheduled_for"), table_name="scheduled_posts")
    op.drop_index(op.f("ix_scheduled_posts_status"), table_name="scheduled_posts")
    op.drop_index(op.f("ix_scheduled_posts_social_account_id"), table_name="scheduled_posts")
    op.drop_index(op.f("ix_scheduled_posts_workspace_id"), table_name="scheduled_posts")
    op.drop_table("scheduled_posts")
