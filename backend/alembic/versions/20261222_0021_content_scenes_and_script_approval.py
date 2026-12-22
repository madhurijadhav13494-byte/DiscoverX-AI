"""content scenes table and script approval columns

Revision ID: 0021_content_scenes_approval
Revises: 0020_provider_usage_approval
Create Date: 2026-12-22 14:10:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_content_scenes_approval"
down_revision: str | Sequence[str] | None = "0020_provider_usage_approval"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create normalized scenes table and add approval columns to scripts."""
    op.create_table(
        "scenes",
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
        sa.Column("script_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("scene_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("narration", sa.Text(), nullable=False),
        sa.Column("visual_instructions", sa.Text(), nullable=False),
        sa.Column("subtitle_text", sa.Text(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_scenes_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["script_id"],
            ["scripts.id"],
            name=op.f("fk_scenes_script_id_scripts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_scenes")),
    )
    op.create_index(op.f("ix_scenes_workspace_id"), "scenes", ["workspace_id"])
    op.create_index(op.f("ix_scenes_script_id"), "scenes", ["script_id"])

    with op.batch_alter_table("scripts") as batch_op:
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
            op.f("fk_scripts_approved_by_user_id_users"),
            "users",
            ["approved_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(op.f("ix_scripts_approval_status"), ["approval_status"])


def downgrade() -> None:
    """Drop script approval columns and normalized scenes table."""
    with op.batch_alter_table("scripts") as batch_op:
        batch_op.drop_index(op.f("ix_scripts_approval_status"))
        batch_op.drop_constraint(op.f("fk_scripts_approved_by_user_id_users"), type_="foreignkey")
        batch_op.drop_column("approval_notes")
        batch_op.drop_column("approved_at")
        batch_op.drop_column("approved_by_user_id")
        batch_op.drop_column("approval_status")

    op.drop_index(op.f("ix_scenes_script_id"), table_name="scenes")
    op.drop_index(op.f("ix_scenes_workspace_id"), table_name="scenes")
    op.drop_table("scenes")
