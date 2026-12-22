"""media_assets and generated_videos tables

Revision ID: 0023_media_assets_gen_videos
Revises: 0022_billing_plans_payments_tx
Create Date: 2026-12-22 14:35:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_media_assets_gen_videos"
down_revision: str | Sequence[str] | None = "0022_billing_plans_payments_tx"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create media_assets and generated_videos tables (video_jobs already exists)."""
    op.create_table(
        "media_assets",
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
        sa.Column("video_job_id", sa.Uuid(), nullable=True),
        sa.Column("scene_number", sa.Integer(), nullable=False),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("source_provider", sa.String(length=64), nullable=False),
        sa.Column("external_asset_id", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("media_url", sa.String(length=512), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column("license_type", sa.String(length=64), nullable=False),
        sa.Column("license_url", sa.String(length=512), nullable=True),
        sa.Column("attribution", sa.String(length=256), nullable=True),
        sa.Column("is_licensed", sa.Boolean(), nullable=False),
        sa.Column("copyright_cleared", sa.Boolean(), nullable=False),
        sa.Column("approved_for_use", sa.Boolean(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_media_assets_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_job_id"],
            ["video_jobs.id"],
            name=op.f("fk_media_assets_video_job_id_video_jobs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_media_assets")),
    )
    op.create_index(
        op.f("ix_media_assets_workspace_id"), "media_assets", ["workspace_id"], unique=False
    )
    op.create_index(
        op.f("ix_media_assets_video_job_id"), "media_assets", ["video_job_id"], unique=False
    )

    op.create_table(
        "generated_videos",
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
        sa.Column("script_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("aspect_ratio", sa.String(length=16), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("filename", sa.String(length=256), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("codec", sa.String(length=64), nullable=False),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("validation_status", sa.String(length=32), nullable=False),
        sa.Column("render_provider", sa.String(length=32), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_generated_videos_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["video_job_id"],
            ["video_jobs.id"],
            name=op.f("fk_generated_videos_video_job_id_video_jobs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["script_id"],
            ["scripts.id"],
            name=op.f("fk_generated_videos_script_id_scripts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_generated_videos")),
    )
    op.create_index(
        op.f("ix_generated_videos_workspace_id"),
        "generated_videos",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_generated_videos_video_job_id"),
        "generated_videos",
        ["video_job_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_generated_videos_script_id"),
        "generated_videos",
        ["script_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop generated_videos and media_assets tables."""
    op.drop_index(op.f("ix_generated_videos_script_id"), table_name="generated_videos")
    op.drop_index(op.f("ix_generated_videos_video_job_id"), table_name="generated_videos")
    op.drop_index(op.f("ix_generated_videos_workspace_id"), table_name="generated_videos")
    op.drop_table("generated_videos")

    op.drop_index(op.f("ix_media_assets_video_job_id"), table_name="media_assets")
    op.drop_index(op.f("ix_media_assets_workspace_id"), table_name="media_assets")
    op.drop_table("media_assets")
