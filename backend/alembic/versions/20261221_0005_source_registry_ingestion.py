"""source registry and ingestion tables

Revision ID: 0005_source_registry_ingestion
Revises: 0004_subscriptions_deletion
Create Date: 2026-12-21 16:00:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from app.modules.sources.models import EMBEDDING_DIMENSIONS, EmbeddingVector

# revision identifiers, used by Alembic.
revision: str = "0005_source_registry_ingestion"
down_revision: str | Sequence[str] | None = "0004_subscriptions_deletion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create source registry, ingestion runs, raw payloads, and normalized articles tables."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "sources",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("connector_type", sa.String(length=32), nullable=False),
        sa.Column("endpoint_url", sa.String(length=2048), nullable=False),
        sa.Column("poll_interval_seconds", sa.Integer(), nullable=False, server_default="900"),
        sa.Column(
            "poll_schedule", sa.String(length=100), nullable=False, server_default="*/15 * * * *"
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("last_polled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_poll_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_status", sa.String(length=32), nullable=True),
        sa.Column("last_test_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sources")),
    )
    op.create_index(op.f("ix_sources_workspace_id"), "sources", ["workspace_id"])
    op.create_index(op.f("ix_sources_next_poll_at"), "sources", ["next_poll_at"])
    op.create_index(op.f("ix_sources_deleted_at"), "sources", ["deleted_at"])

    op.create_table(
        "ingestion_runs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="running"),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("new_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ingestion_runs")),
        sa.UniqueConstraint(
            "source_id",
            "idempotency_key",
            name="uq_ingestion_runs_source_idempotency",
        ),
    )
    op.create_index(op.f("ix_ingestion_runs_workspace_id"), "ingestion_runs", ["workspace_id"])
    op.create_index(op.f("ix_ingestion_runs_source_id"), "ingestion_runs", ["source_id"])

    op.create_table(
        "raw_payloads",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ingestion_run_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("external_id", sa.String(length=512), nullable=True),
        sa.Column(
            "content_type",
            sa.String(length=100),
            nullable=False,
            server_default="application/json",
        ),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("raw_body", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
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
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["ingestion_run_id"], ["ingestion_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raw_payloads")),
    )
    op.create_index(op.f("ix_raw_payloads_workspace_id"), "raw_payloads", ["workspace_id"])
    op.create_index(op.f("ix_raw_payloads_source_id"), "raw_payloads", ["source_id"])
    op.create_index(op.f("ix_raw_payloads_ingestion_run_id"), "raw_payloads", ["ingestion_run_id"])
    op.create_index(op.f("ix_raw_payloads_payload_hash"), "raw_payloads", ["payload_hash"])

    op.create_table(
        "normalized_articles",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("raw_payload_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("canonical_url", sa.String(length=2048), nullable=False),
        sa.Column("canonical_url_hash", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("content_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("publisher", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("author", sa.String(length=255), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("embedding", EmbeddingVector(EMBEDDING_DIMENSIONS), nullable=True),
        sa.Column("is_duplicate", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("duplicate_of_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("duplicate_match_type", sa.String(length=32), nullable=True),
        sa.Column("duplicate_score", sa.Float(), nullable=True),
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
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["raw_payload_id"], ["raw_payloads.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["duplicate_of_id"], ["normalized_articles.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_normalized_articles")),
    )
    op.create_index(
        op.f("ix_normalized_articles_workspace_id"), "normalized_articles", ["workspace_id"]
    )
    op.create_index(op.f("ix_normalized_articles_source_id"), "normalized_articles", ["source_id"])
    op.create_index(
        op.f("ix_normalized_articles_raw_payload_id"),
        "normalized_articles",
        ["raw_payload_id"],
    )
    op.create_index(
        op.f("ix_normalized_articles_is_duplicate"), "normalized_articles", ["is_duplicate"]
    )
    op.create_index(
        op.f("ix_normalized_articles_duplicate_of_id"),
        "normalized_articles",
        ["duplicate_of_id"],
    )
    op.create_index(
        "ix_normalized_articles_ws_url_hash",
        "normalized_articles",
        ["workspace_id", "canonical_url_hash"],
    )
    op.create_index(
        "ix_normalized_articles_ws_content_hash",
        "normalized_articles",
        ["workspace_id", "content_hash"],
    )


def downgrade() -> None:
    """Drop normalized articles, raw payloads, ingestion runs, and sources tables."""
    op.drop_table("normalized_articles")
    op.drop_table("raw_payloads")
    op.drop_table("ingestion_runs")
    op.drop_table("sources")
