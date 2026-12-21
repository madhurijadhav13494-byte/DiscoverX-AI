"""event clustering and source health monitoring

Revision ID: 0006_event_clustering_health
Revises: 0005_source_registry_ingestion
Create Date: 2026-12-21 18:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from app.modules.sources.models import EMBEDDING_DIMENSIONS, EmbeddingVector

# revision identifiers, used by Alembic.
revision: str = "0006_event_clustering_health"
down_revision: str | Sequence[str] | None = "0005_source_registry_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add source health/retry fields, ingestion retry metadata, and discovery event tables."""
    with op.batch_alter_table("sources") as batch_op:
        batch_op.add_column(
            sa.Column(
                "source_identity",
                sa.String(length=100),
                nullable=False,
                server_default="custom_rss",
            )
        )
        batch_op.add_column(
            sa.Column(
                "verification_status",
                sa.String(length=32),
                nullable=False,
                server_default="unverified",
            )
        )
        batch_op.add_column(
            sa.Column(
                "health_status",
                sa.String(length=32),
                nullable=False,
                server_default="healthy",
            )
        )
        batch_op.add_column(
            sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("total_failures", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3")
        )
        batch_op.add_column(sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index(op.f("ix_sources_next_retry_at"), ["next_retry_at"])

    with op.batch_alter_table("ingestion_runs") as batch_op:
        batch_op.add_column(
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(sa.Column("retry_of_run_id", sa.Uuid(as_uuid=True), nullable=True))
        batch_op.add_column(
            sa.Column(
                "outcome",
                sa.String(length=32),
                nullable=False,
                server_default="pending",
            )
        )
        batch_op.create_foreign_key(
            "fk_ingestion_runs_retry_of_run_id",
            "ingestion_runs",
            ["retry_of_run_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "discovery_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("primary_article_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("categories", sa.JSON(), nullable=False),
        sa.Column("entities", sa.JSON(), nullable=False),
        sa.Column("earliest_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latest_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("article_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("embedding", EmbeddingVector(EMBEDDING_DIMENSIONS), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["primary_article_id"], ["normalized_articles.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_events")),
    )
    op.create_index(op.f("ix_discovery_events_workspace_id"), "discovery_events", ["workspace_id"])
    op.create_index(
        op.f("ix_discovery_events_primary_article_id"),
        "discovery_events",
        ["primary_article_id"],
    )

    op.create_table(
        "event_attributions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("discovery_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("article_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=False),
        sa.Column("publisher", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "source_identity",
            sa.String(length=100),
            nullable=False,
            server_default="custom_rss",
        ),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="unverified",
        ),
        sa.Column("match_type", sa.String(length=32), nullable=False, server_default="primary"),
        sa.Column("match_score", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["discovery_event_id"], ["discovery_events.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["article_id"], ["normalized_articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_attributions")),
        sa.UniqueConstraint(
            "discovery_event_id",
            "article_id",
            name="uq_event_attributions_event_article",
        ),
    )
    op.create_index(
        op.f("ix_event_attributions_workspace_id"), "event_attributions", ["workspace_id"]
    )
    op.create_index(
        op.f("ix_event_attributions_discovery_event_id"),
        "event_attributions",
        ["discovery_event_id"],
    )
    op.create_index(op.f("ix_event_attributions_article_id"), "event_attributions", ["article_id"])
    op.create_index(op.f("ix_event_attributions_source_id"), "event_attributions", ["source_id"])


def downgrade() -> None:
    """Drop discovery event tables and remove health/retry columns."""
    op.drop_index(op.f("ix_event_attributions_source_id"), table_name="event_attributions")
    op.drop_index(op.f("ix_event_attributions_article_id"), table_name="event_attributions")
    op.drop_index(op.f("ix_event_attributions_discovery_event_id"), table_name="event_attributions")
    op.drop_index(op.f("ix_event_attributions_workspace_id"), table_name="event_attributions")
    op.drop_table("event_attributions")

    op.drop_index(op.f("ix_discovery_events_primary_article_id"), table_name="discovery_events")
    op.drop_index(op.f("ix_discovery_events_workspace_id"), table_name="discovery_events")
    op.drop_table("discovery_events")

    with op.batch_alter_table("ingestion_runs") as batch_op:
        batch_op.drop_constraint("fk_ingestion_runs_retry_of_run_id", type_="foreignkey")
        batch_op.drop_column("outcome")
        batch_op.drop_column("retry_of_run_id")
        batch_op.drop_column("retry_count")

    with op.batch_alter_table("sources") as batch_op:
        batch_op.drop_index(op.f("ix_sources_next_retry_at"))
        batch_op.drop_column("next_retry_at")
        batch_op.drop_column("max_retries")
        batch_op.drop_column("retry_count")
        batch_op.drop_column("last_failure_at")
        batch_op.drop_column("last_success_at")
        batch_op.drop_column("total_failures")
        batch_op.drop_column("consecutive_failures")
        batch_op.drop_column("health_status")
        batch_op.drop_column("verification_status")
        batch_op.drop_column("source_identity")
