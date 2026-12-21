"""video generation jobs and licensed video assets

Revision ID: 0011_video_jobs_and_assets
Revises: 0010_content_projects_scripts
Create Date: 2026-12-21 17:30:00.000000

"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_video_jobs_and_assets"
down_revision = "0010_content_projects_scripts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "video_jobs",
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
        sa.Column("content_project_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("retry_of_job_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("render_provider", sa.String(length=32), nullable=False),
        sa.Column("aspect_ratios", sa.JSON(), nullable=False),
        sa.Column("branding_config", sa.JSON(), nullable=False),
        sa.Column("scene_plan", sa.JSON(), nullable=False),
        sa.Column("voiceover_metadata", sa.JSON(), nullable=False),
        sa.Column("subtitles_srt", sa.Text(), nullable=True),
        sa.Column("subtitles_vtt", sa.Text(), nullable=True),
        sa.Column("render_outputs", sa.JSON(), nullable=False),
        sa.Column("validation_status", sa.String(length=32), nullable=False),
        sa.Column("validation_checks", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("simulate_validation_failure", sa.Boolean(), nullable=False),
        sa.Column("total_duration_seconds", sa.Integer(), nullable=False),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_video_jobs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["script_id"],
            ["scripts.id"],
            name=op.f("fk_video_jobs_script_id_scripts"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["content_project_id"],
            ["content_projects.id"],
            name=op.f("fk_video_jobs_content_project_id_content_projects"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name=op.f("fk_video_jobs_created_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["retry_of_job_id"],
            ["video_jobs.id"],
            name=op.f("fk_video_jobs_retry_of_job_id_video_jobs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_video_jobs")),
    )
    op.create_index(
        op.f("ix_video_jobs_workspace_id"), "video_jobs", ["workspace_id"], unique=False
    )
    op.create_index(op.f("ix_video_jobs_script_id"), "video_jobs", ["script_id"], unique=False)
    op.create_index(
        op.f("ix_video_jobs_content_project_id"),
        "video_jobs",
        ["content_project_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_video_jobs_retry_of_job_id"), "video_jobs", ["retry_of_job_id"], unique=False
    )
    op.create_index(op.f("ix_video_jobs_status"), "video_jobs", ["status"], unique=False)

    op.create_table(
        "video_assets",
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
        sa.Column("scene_number", sa.Integer(), nullable=False),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("source_provider", sa.String(length=64), nullable=False),
        sa.Column("external_asset_id", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("media_url", sa.String(length=512), nullable=False),
        sa.Column("license_type", sa.String(length=64), nullable=False),
        sa.Column("license_url", sa.String(length=512), nullable=True),
        sa.Column("attribution", sa.String(length=256), nullable=True),
        sa.Column("is_licensed", sa.Boolean(), nullable=False),
        sa.Column("copyright_cleared", sa.Boolean(), nullable=False),
        sa.Column("approved_for_use", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_video_assets_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_job_id"],
            ["video_jobs.id"],
            name=op.f("fk_video_assets_video_job_id_video_jobs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_video_assets")),
    )
    op.create_index(
        op.f("ix_video_assets_workspace_id"), "video_assets", ["workspace_id"], unique=False
    )
    op.create_index(
        op.f("ix_video_assets_video_job_id"), "video_assets", ["video_job_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_video_assets_video_job_id"), table_name="video_assets")
    op.drop_index(op.f("ix_video_assets_workspace_id"), table_name="video_assets")
    op.drop_table("video_assets")
    op.drop_index(op.f("ix_video_jobs_status"), table_name="video_jobs")
    op.drop_index(op.f("ix_video_jobs_retry_of_job_id"), table_name="video_jobs")
    op.drop_index(op.f("ix_video_jobs_content_project_id"), table_name="video_jobs")
    op.drop_index(op.f("ix_video_jobs_script_id"), table_name="video_jobs")
    op.drop_index(op.f("ix_video_jobs_workspace_id"), table_name="video_jobs")
    op.drop_table("video_jobs")
