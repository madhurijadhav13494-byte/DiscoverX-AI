"""normalized discovery event tables (categories, entities, event_sources, scores)

Revision ID: 0018_discovery_event_tables
Revises: 0017_orchestration_and_jobs
Create Date: 2026-12-22 13:25:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0018_discovery_event_tables"
down_revision: str | Sequence[str] | None = "0017_orchestration_and_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create normalized discovery event taxonomy, entity, attribution, and score tables."""
    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.UniqueConstraint("slug", name="uq_categories_slug"),
    )
    op.create_index(op.f("ix_categories_slug"), "categories", ["slug"])

    op.create_table(
        "article_categories",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("article_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("category_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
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
        sa.ForeignKeyConstraint(["article_id"], ["normalized_articles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_article_categories")),
        sa.UniqueConstraint("article_id", "category_id", name="uq_article_categories_art_cat"),
    )
    op.create_index(op.f("ix_article_categories_article_id"), "article_categories", ["article_id"])
    op.create_index(
        op.f("ix_article_categories_category_id"), "article_categories", ["category_id"]
    )

    op.create_table(
        "event_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("discovery_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("article_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=False),
        sa.Column("publisher", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("match_type", sa.String(length=32), nullable=False, server_default="primary"),
        sa.Column("match_score", sa.Float(), nullable=False, server_default="1.0"),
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
        sa.ForeignKeyConstraint(
            ["discovery_event_id"], ["discovery_events.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["article_id"], ["normalized_articles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_sources")),
        sa.UniqueConstraint(
            "discovery_event_id", "article_id", name="uq_event_sources_event_article"
        ),
    )
    op.create_index(
        op.f("ix_event_sources_discovery_event_id"), "event_sources", ["discovery_event_id"]
    )
    op.create_index(op.f("ix_event_sources_source_id"), "event_sources", ["source_id"])
    op.create_index(op.f("ix_event_sources_article_id"), "event_sources", ["article_id"])

    op.create_table(
        "technology_entities",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False, server_default="technology"),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_technology_entities")),
        sa.UniqueConstraint("slug", name="uq_technology_entities_slug"),
    )
    op.create_index(op.f("ix_technology_entities_slug"), "technology_entities", ["slug"])

    op.create_table(
        "event_entities",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("discovery_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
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
        sa.ForeignKeyConstraint(
            ["discovery_event_id"], ["discovery_events.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["entity_id"], ["technology_entities.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_entities")),
        sa.UniqueConstraint("discovery_event_id", "entity_id", name="uq_event_entities_evt_ent"),
    )
    op.create_index(
        op.f("ix_event_entities_discovery_event_id"), "event_entities", ["discovery_event_id"]
    )
    op.create_index(op.f("ix_event_entities_entity_id"), "event_entities", ["entity_id"])

    op.create_table(
        "discovery_scores",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("discovery_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("importance_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("trending_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("content_opportunity_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("importance_breakdown", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("trending_breakdown", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("opportunity_breakdown", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column(
            "scored_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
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
        sa.ForeignKeyConstraint(
            ["discovery_event_id"], ["discovery_events.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_scores")),
        sa.UniqueConstraint("discovery_event_id", name="uq_discovery_scores_event_id"),
    )
    op.create_index(
        op.f("ix_discovery_scores_discovery_event_id"),
        "discovery_scores",
        ["discovery_event_id"],
    )


def downgrade() -> None:
    """Drop normalized discovery event tables."""
    op.drop_index(op.f("ix_discovery_scores_discovery_event_id"), table_name="discovery_scores")
    op.drop_table("discovery_scores")

    op.drop_index(op.f("ix_event_entities_entity_id"), table_name="event_entities")
    op.drop_index(op.f("ix_event_entities_discovery_event_id"), table_name="event_entities")
    op.drop_table("event_entities")

    op.drop_index(op.f("ix_technology_entities_slug"), table_name="technology_entities")
    op.drop_table("technology_entities")

    op.drop_index(op.f("ix_event_sources_article_id"), table_name="event_sources")
    op.drop_index(op.f("ix_event_sources_source_id"), table_name="event_sources")
    op.drop_index(op.f("ix_event_sources_discovery_event_id"), table_name="event_sources")
    op.drop_table("event_sources")

    op.drop_index(op.f("ix_article_categories_category_id"), table_name="article_categories")
    op.drop_index(op.f("ix_article_categories_article_id"), table_name="article_categories")
    op.drop_table("article_categories")

    op.drop_index(op.f("ix_categories_slug"), table_name="categories")
    op.drop_table("categories")
