"""personalization tables: user_preferences, user_topics, saved_discoveries, discovery_alerts

Revision ID: 0025_personalization_tables
Revises: 0024_publishing_tables
Create Date: 2026-12-23 18:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_personalization_tables"
down_revision: str | Sequence[str] | None = "0024_publishing_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create personalization tables for preferences, topics, saved discoveries, and alerts."""
    inspector = sa.inspect(op.get_bind())

    if not inspector.has_table("user_preferences"):
        op.create_table(
            "user_preferences",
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
            sa.Column("preferred_categories", sa.JSON(), nullable=False),
            sa.Column("muted_categories", sa.JSON(), nullable=False),
            sa.Column("muted_sources", sa.JSON(), nullable=False),
            sa.Column("min_importance_score", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column(
                "digest_frequency",
                sa.String(length=32),
                nullable=False,
                server_default="daily",
            ),
            sa.Column("alerts_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name=op.f("fk_user_preferences_user_id_users"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name=op.f("fk_user_preferences_workspace_id_workspaces"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_user_preferences")),
            sa.UniqueConstraint(
                "workspace_id",
                "user_id",
                name="uq_user_preferences_ws_user",
            ),
        )
        op.create_index("ix_user_preferences_workspace_id", "user_preferences", ["workspace_id"])
        op.create_index("ix_user_preferences_user_id", "user_preferences", ["user_id"])

    if not inspector.has_table("user_topics"):
        op.create_table(
            "user_topics",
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
            sa.Column("topic", sa.String(length=120), nullable=False),
            sa.Column("weight", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name=op.f("fk_user_topics_user_id_users"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name=op.f("fk_user_topics_workspace_id_workspaces"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_user_topics")),
            sa.UniqueConstraint(
                "workspace_id",
                "user_id",
                "topic",
                name="uq_user_topics_ws_user_topic",
            ),
        )
        op.create_index("ix_user_topics_workspace_id", "user_topics", ["workspace_id"])
        op.create_index("ix_user_topics_user_id", "user_topics", ["user_id"])

    if not inspector.has_table("saved_discoveries"):
        op.create_table(
            "saved_discoveries",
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
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("tags", sa.JSON(), nullable=False),
            sa.ForeignKeyConstraint(
                ["discovery_event_id"],
                ["discovery_events.id"],
                name=op.f("fk_saved_discoveries_discovery_event_id_discovery_events"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name=op.f("fk_saved_discoveries_user_id_users"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name=op.f("fk_saved_discoveries_workspace_id_workspaces"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_saved_discoveries")),
            sa.UniqueConstraint(
                "workspace_id",
                "user_id",
                "discovery_event_id",
                name="uq_saved_discoveries_ws_user_event",
            ),
        )
        op.create_index("ix_saved_discoveries_workspace_id", "saved_discoveries", ["workspace_id"])
        op.create_index("ix_saved_discoveries_user_id", "saved_discoveries", ["user_id"])
        op.create_index(
            "ix_saved_discoveries_discovery_event_id",
            "saved_discoveries",
            ["discovery_event_id"],
        )

    if not inspector.has_table("discovery_alerts"):
        op.create_table(
            "discovery_alerts",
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
            sa.Column("discovery_event_id", sa.Uuid(), nullable=True),
            sa.Column("topic", sa.String(length=120), nullable=True),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("priority", sa.String(length=32), nullable=False, server_default="normal"),
            sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["discovery_event_id"],
                ["discovery_events.id"],
                name=op.f("fk_discovery_alerts_discovery_event_id_discovery_events"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["user_id"],
                ["users.id"],
                name=op.f("fk_discovery_alerts_user_id_users"),
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["workspace_id"],
                ["workspaces.id"],
                name=op.f("fk_discovery_alerts_workspace_id_workspaces"),
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_alerts")),
        )
        op.create_index("ix_discovery_alerts_workspace_id", "discovery_alerts", ["workspace_id"])
        op.create_index("ix_discovery_alerts_user_id", "discovery_alerts", ["user_id"])
        op.create_index(
            "ix_discovery_alerts_discovery_event_id",
            "discovery_alerts",
            ["discovery_event_id"],
        )


def downgrade() -> None:
    """Drop personalization tables created in 0025_personalization_tables."""
    inspector = sa.inspect(op.get_bind())

    if inspector.has_table("discovery_alerts"):
        op.drop_index("ix_discovery_alerts_discovery_event_id", table_name="discovery_alerts")
        op.drop_index("ix_discovery_alerts_user_id", table_name="discovery_alerts")
        op.drop_index("ix_discovery_alerts_workspace_id", table_name="discovery_alerts")
        op.drop_table("discovery_alerts")

    if inspector.has_table("saved_discoveries"):
        op.drop_index("ix_saved_discoveries_discovery_event_id", table_name="saved_discoveries")
        op.drop_index("ix_saved_discoveries_user_id", table_name="saved_discoveries")
        op.drop_index("ix_saved_discoveries_workspace_id", table_name="saved_discoveries")
        op.drop_table("saved_discoveries")

    if inspector.has_table("user_topics"):
        op.drop_index("ix_user_topics_user_id", table_name="user_topics")
        op.drop_index("ix_user_topics_workspace_id", table_name="user_topics")
        op.drop_table("user_topics")

    if inspector.has_table("user_preferences"):
        op.drop_index("ix_user_preferences_user_id", table_name="user_preferences")
        op.drop_index("ix_user_preferences_workspace_id", table_name="user_preferences")
        op.drop_table("user_preferences")
