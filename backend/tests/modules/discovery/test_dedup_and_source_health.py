from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from app.core.config import Settings
from app.modules.identity.models import Workspace
from app.modules.sources.models import NormalizedArticle, Source
from app.modules.sources.service import ingest_source
from app.workers.celery_app import celery_app
from app.workers.ingestion_tasks import (
    build_ingestion_beat_schedule,
    configure_ingestion_beat,
    ingest_source_task,
    poll_due_sources,
    record_ingestion_failure,
    retry_due_sources,
)
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

FEED_PRIMARY = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Primary Source</title>
    <item>
      <title>Pgvector HNSW Indexing</title>
      <link>https://primary.example.com/pgvector-hnsw</link>
      <description>Fast semantic similarity search in PostgreSQL with pgvector HNSW.</description>
      <pubDate>Mon, 21 Dec 2026 09:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

FEED_DUPLICATE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Secondary Source</title>
    <item>
      <title>Pgvector HNSW Indexing</title>
      <link>https://primary.example.com/pgvector-hnsw?utm_source=mirror</link>
      <description>Fast semantic similarity search in PostgreSQL with pgvector HNSW.</description>
      <pubDate>Mon, 21 Dec 2026 09:30:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""


def test_dedup_across_sources_and_windows(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed = seeded_db
    workspace_id = uuid.UUID(str(seed["workspace_primary_id"]))

    with session_factory() as db:
        ws = db.scalar(select(Workspace).where(Workspace.id == workspace_id))
        assert ws is not None
        s1 = Source(
            workspace_id=ws.id,
            name="Primary RSS",
            connector_type="rss",
            endpoint_url="https://primary.example.com/rss.xml",
            is_active=True,
        )
        s2 = Source(
            workspace_id=ws.id,
            name="Secondary RSS",
            connector_type="rss",
            endpoint_url="https://secondary.example.com/rss.xml",
            is_active=True,
        )
        db.add_all([s1, s2])
        db.commit()
        db.refresh(s1)
        db.refresh(s2)

        run1 = ingest_source(db, source=s1, raw_content=FEED_PRIMARY)
        assert run1 is not None
        assert run1.status == "completed"
        assert run1.new_count == 1
        assert run1.duplicate_count == 0

        run2 = ingest_source(db, source=s2, raw_content=FEED_DUPLICATE)
        assert run2 is not None
        assert run2.status == "completed"
        assert run2.new_count == 0
        assert run2.duplicate_count == 1

        articles = db.scalars(
            select(NormalizedArticle).where(NormalizedArticle.workspace_id == ws.id)
        ).all()
        assert len(articles) == 2
        dup_articles = [a for a in articles if a.is_duplicate]
        assert len(dup_articles) == 1
        assert dup_articles[0].duplicate_match_type == "exact_url"


def test_source_health_failure_recording_retries_and_beat_config(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed = seeded_db
    workspace_id = uuid.UUID(str(seed["workspace_primary_id"]))

    custom_settings = Settings(
        database_url="postgresql://discoverx:discoverx@localhost:5432/discoverx",
        ingestion_poll_interval_seconds=120.0,
        ingestion_retry_interval_seconds=45.0,
    )
    beat = build_ingestion_beat_schedule(custom_settings)
    assert beat["poll-due-sources-configurable"]["schedule"] == 120.0
    assert beat["retry-due-sources-configurable"]["schedule"] == 45.0
    merged = configure_ingestion_beat(celery_app, custom_settings)
    assert merged["poll-due-sources-configurable"]["task"] == "app.worker.poll_due_sources"

    with session_factory() as db:
        source = Source(
            workspace_id=workspace_id,
            name="Flaky Source",
            connector_type="rss",
            endpoint_url="https://flaky.example.com/rss.xml",
            is_active=True,
            max_retries=2,
        )
        db.add(source)
        db.commit()
        db.refresh(source)
        source_id = source.id

        failed_run = record_ingestion_failure(
            db,
            source=source,
            error_message="Connection timed out",
        )
        assert failed_run.status == "failed"
        assert failed_run.outcome == "failed"
        assert failed_run.retry_count == 1
        assert source.consecutive_failures == 1
        assert source.total_failures == 1
        assert source.health_status == "degraded"
        assert source.next_retry_at is not None

        # Make retry due now and verify retry_due_sources picks it up
        source.next_retry_at = datetime.now(UTC) - timedelta(seconds=5)
        db.add(source)
        db.commit()

    with (
        patch("app.workers.ingestion_tasks.get_session_factory", return_value=session_factory),
        patch(
            "app.modules.sources.service.fetch_source_payload",
            return_value=(200, "application/xml", FEED_PRIMARY),
        ),
    ):
        retry_res = retry_due_sources.run()
        assert retry_res["retried"] >= 1
        assert retry_res["succeeded"] >= 1

        poll_res = poll_due_sources.run()
        assert poll_res["polled"] >= 0

        single_res = ingest_source_task.run(source_id=str(source_id))
        assert single_res["status"] in {"completed", "duplicate_window_skipped"}

    with session_factory() as db:
        refreshed = db.scalar(select(Source).where(Source.id == source_id))
        assert refreshed is not None
        assert refreshed.health_status == "healthy"
        assert refreshed.consecutive_failures == 0
