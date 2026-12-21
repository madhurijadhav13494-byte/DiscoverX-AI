"""social accounts and publishing posts

Revision ID: 0012_social_accounts_and_posts
Revises: 0011_video_jobs_and_assets
Create Date: 2026-12-21 17:40:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_social_accounts_and_posts"
down_revision = "0011_video_jobs_and_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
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
        op.f("ix_social_accounts_workspace_id"), "social_accounts", ["workspace_id"], unique=False
    )
    op.create_index(
        op.f("ix_social_accounts_platform"), "social_accounts", ["platform"], unique=False
    )
    op.create_index(op.f("ix_social_accounts_status"), "social_accounts", ["status"], unique=False)

    op.create_table(
        "social_posts",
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
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("prepared_caption", sa.Text(), nullable=False),
        sa.Column("prepared_hashtags", sa.JSON(), nullable=False),
        sa.Column("prepared_thumbnail", sa.JSON(), nullable=False),
        sa.Column("compatibility_report", sa.JSON(), nullable=False),
        sa.Column("capabilities_used", sa.JSON(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("platform_post_id", sa.String(length=256), nullable=True),
        sa.Column("platform_post_url", sa.String(length=512), nullable=True),
        sa.Column("platform_response", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("simulate_publish_failure", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_social_posts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_job_id"],
            ["video_jobs.id"],
            name=op.f("fk_social_posts_video_job_id_video_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["social_account_id"],
            ["social_accounts.id"],
            name=op.f("fk_social_posts_social_account_id_social_accounts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_social_posts_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["approved_by_user_id"],
            ["users.id"],
            name=op.f("fk_social_posts_approved_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_social_posts")),
    )
    op.create_index(
        op.f("ix_social_posts_workspace_id"), "social_posts", ["workspace_id"], unique=False
    )
    op.create_index(
        op.f("ix_social_posts_video_job_id"), "social_posts", ["video_job_id"], unique=False
    )
    op.create_index(
        op.f("ix_social_posts_social_account_id"),
        "social_posts",
        ["social_account_id"],
        unique=False,
    )
    op.create_index(op.f("ix_social_posts_platform"), "social_posts", ["platform"], unique=False)
    op.create_index(op.f("ix_social_posts_status"), "social_posts", ["status"], unique=False)
    op.create_index(
        op.f("ix_social_posts_approval_status"),
        "social_posts",
        ["approval_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_social_posts_approval_status"), table_name="social_posts")
    op.drop_index(op.f("ix_social_posts_status"), table_name="social_posts")
    op.drop_index(op.f("ix_social_posts_platform"), table_name="social_posts")
    op.drop_index(op.f("ix_social_posts_social_account_id"), table_name="social_posts")
    op.drop_index(op.f("ix_social_posts_video_job_id"), table_name="social_posts")
    op.drop_index(op.f("ix_social_posts_workspace_id"), table_name="social_posts")
    op.drop_table("social_posts")

    op.drop_index(op.f("ix_social_accounts_status"), table_name="social_accounts")
    op.drop_index(op.f("ix_social_accounts_platform"), table_name="social_accounts")
    op.drop_index(op.f("ix_social_accounts_workspace_id"), table_name="social_accounts")
    op.drop_table("social_accounts")
