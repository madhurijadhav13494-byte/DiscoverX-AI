"""discovery user interactions for save, dismiss, and personalization

Revision ID: 0008_discovery_interactions
Revises: 0007_discovery_agent_scoring
Create Date: 2026-12-21 21:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008_discovery_interactions"
down_revision: str | Sequence[str] | None = "0007_discovery_agent_scoring"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create discovery_interactions table for save/dismiss personalization."""
    op.create_table(
        "discovery_interactions",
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
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("discovery_event_id", sa.Uuid(), nullable=False),
        sa.Column("interaction_type", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"],
            ["discovery_events.id"],
            name=op.f("fk_discovery_interactions_discovery_event_id_discovery_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_discovery_interactions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_discovery_interactions_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_interactions")),
        sa.UniqueConstraint(
            "workspace_id",
            "user_id",
            "discovery_event_id",
            name="uq_discovery_interactions_ws_user_event",
        ),
    )
    op.create_index(
        "ix_discovery_interactions_workspace_id",
        "discovery_interactions",
        ["workspace_id"],
    )
    op.create_index(
        "ix_discovery_interactions_user_id",
        "discovery_interactions",
        ["user_id"],
    )
    op.create_index(
        "ix_discovery_interactions_discovery_event_id",
        "discovery_interactions",
        ["discovery_event_id"],
    )


def downgrade() -> None:
    """Drop discovery_interactions table."""
    op.drop_index(
        "ix_discovery_interactions_discovery_event_id",
        table_name="discovery_interactions",
    )
    op.drop_index("ix_discovery_interactions_user_id", table_name="discovery_interactions")
    op.drop_index("ix_discovery_interactions_workspace_id", table_name="discovery_interactions")
    op.drop_table("discovery_interactions")
