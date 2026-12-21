"""discovery agent scoring, history, and topic follows

Revision ID: 0007_discovery_agent_scoring
Revises: 0006_event_clustering_health
Create Date: 2026-12-21 19:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007_discovery_agent_scoring"
down_revision: str | Sequence[str] | None = "0006_event_clustering_health"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add Discovery Agent scoring columns and agent_runs / history / topic_follows tables."""
    with op.batch_alter_table("discovery_events") as batch_op:
        batch_op.add_column(
            sa.Column(
                "primary_category",
                sa.String(length=100),
                nullable=False,
                server_default="AI",
            )
        )
        batch_op.add_column(
            sa.Column(
                "importance_score",
                sa.Float(),
                nullable=False,
                server_default="0.0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "trending_score",
                sa.Float(),
                nullable=False,
                server_default="0.0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "content_opportunity_score",
                sa.Float(),
                nullable=False,
                server_default="0.0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "score_breakdown",
                sa.JSON(),
                nullable=False,
                server_default="{}",
            )
        )
        batch_op.add_column(sa.Column("classified_at", sa.DateTime(timezone=True), nullable=True))

    op.create_index(
        "ix_discovery_events_primary_category",
        "discovery_events",
        ["primary_category"],
    )
    op.create_index(
        "ix_discovery_events_importance_score",
        "discovery_events",
        ["importance_score"],
    )
    op.create_index(
        "ix_discovery_events_trending_score",
        "discovery_events",
        ["trending_score"],
    )
    op.create_index(
        "ix_discovery_events_content_opportunity_score",
        "discovery_events",
        ["content_opportunity_score"],
    )

    op.create_table(
        "agent_runs",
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
        sa.Column("discovery_event_id", sa.Uuid(), nullable=True),
        sa.Column("agent_name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("model_name", sa.String(length=100), nullable=False),
        sa.Column("input_payload", sa.JSON(), nullable=False),
        sa.Column("output_payload", sa.JSON(), nullable=True),
        sa.Column("tools_used", sa.JSON(), nullable=False),
        sa.Column("max_steps", sa.Integer(), nullable=False),
        sa.Column("steps_taken", sa.Integer(), nullable=False),
        sa.Column("max_tokens", sa.Integer(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"],
            ["discovery_events.id"],
            name=op.f("fk_agent_runs_discovery_event_id_discovery_events"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_agent_runs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_runs")),
    )
    op.create_index("ix_agent_runs_workspace_id", "agent_runs", ["workspace_id"])
    op.create_index("ix_agent_runs_discovery_event_id", "agent_runs", ["discovery_event_id"])
    op.create_index("ix_agent_runs_agent_name", "agent_runs", ["agent_name"])

    op.create_table(
        "discovery_event_history",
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
        sa.Column("discovery_event_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("actor", sa.String(length=100), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"],
            ["discovery_events.id"],
            name=op.f("fk_discovery_event_history_discovery_event_id_discovery_events"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_discovery_event_history_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_event_history")),
    )
    op.create_index(
        "ix_discovery_event_history_workspace_id",
        "discovery_event_history",
        ["workspace_id"],
    )
    op.create_index(
        "ix_discovery_event_history_discovery_event_id",
        "discovery_event_history",
        ["discovery_event_id"],
    )

    op.create_table(
        "topic_follows",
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
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_topic_follows_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_topic_follows_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topic_follows")),
        sa.UniqueConstraint(
            "workspace_id",
            "user_id",
            "topic",
            name="uq_topic_follows_ws_user_topic",
        ),
    )
    op.create_index("ix_topic_follows_workspace_id", "topic_follows", ["workspace_id"])
    op.create_index("ix_topic_follows_user_id", "topic_follows", ["user_id"])


def downgrade() -> None:
    """Drop topic_follows, discovery_event_history, agent_runs, and DiscoveryEvent scoring cols."""
    op.drop_index("ix_topic_follows_user_id", table_name="topic_follows")
    op.drop_index("ix_topic_follows_workspace_id", table_name="topic_follows")
    op.drop_table("topic_follows")

    op.drop_index(
        "ix_discovery_event_history_discovery_event_id",
        table_name="discovery_event_history",
    )
    op.drop_index("ix_discovery_event_history_workspace_id", table_name="discovery_event_history")
    op.drop_table("discovery_event_history")

    op.drop_index("ix_agent_runs_agent_name", table_name="agent_runs")
    op.drop_index("ix_agent_runs_discovery_event_id", table_name="agent_runs")
    op.drop_index("ix_agent_runs_workspace_id", table_name="agent_runs")
    op.drop_table("agent_runs")

    op.drop_index(
        "ix_discovery_events_content_opportunity_score",
        table_name="discovery_events",
    )
    op.drop_index("ix_discovery_events_trending_score", table_name="discovery_events")
    op.drop_index("ix_discovery_events_importance_score", table_name="discovery_events")
    op.drop_index("ix_discovery_events_primary_category", table_name="discovery_events")

    with op.batch_alter_table("discovery_events") as batch_op:
        batch_op.drop_column("classified_at")
        batch_op.drop_column("score_breakdown")
        batch_op.drop_column("content_opportunity_score")
        batch_op.drop_column("trending_score")
        batch_op.drop_column("importance_score")
        batch_op.drop_column("primary_category")
