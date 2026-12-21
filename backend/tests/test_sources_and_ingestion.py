from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import httpx
import pytest
from app.modules.identity.models import Workspace
from app.modules.sources.models import NormalizedArticle, RawPayload, Source
from app.modules.sources.normalization import (
    canonicalize_url,
    compute_text_embedding,
    cosine_similarity,
)
from app.workers.tasks import poll_due_sources, retry_due_sources
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

SAMPLE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Tech Dispatch</title>
    <item>
      <title>Vector Search at Scale</title>
      <link>
        https://News.Example.com:443/articles/vector-search/?utm_source=rss&amp;b=2&amp;a=1#frag
      </link>
      <description>
        &lt;p&gt;Pgvector enables fast cosine similarity search in PostgreSQL.&lt;/p&gt;
      </description>
      <author>Ada Lovelace</author>
      <pubDate>Mon, 21 Dec 2026 09:30:00 GMT</pubDate>
      <guid>item-1</guid>
    </item>
  </channel>
</rss>
"""

SAMPLE_ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Engineering Atom</title>
  <entry>
    <id>atom-1</id>
    <title>Vector Search at Scale</title>
    <link rel="alternate" href="https://news.example.com/articles/vector-search?a=1&amp;b=2"/>
    <summary>Pgvector enables fast cosine similarity search in PostgreSQL.</summary>
    <published>2026-12-21T10:00:00Z</published>
  </entry>
  <entry>
    <id>atom-2</id>
    <title>Vector Search at Scale with Pgvector</title>
    <link rel="alternate" href="https://other.example.com/pgvector-indexing"/>
    <summary>
      Pgvector enables fast cosine similarity search in PostgreSQL databases.
    </summary>
    <published>2026-12-21T11:00:00Z</published>
  </entry>
</feed>
"""


def test_canonicalize_url_and_embedding() -> None:
    assert (
        canonicalize_url("https://Example.COM:443/posts/hello/?utm_source=x&z=2&a=1#section")
        == "https://example.com/posts/hello?a=1&z=2"
    )
    vec_a = compute_text_embedding(
        "Vector Search at Scale",
        "Pgvector enables fast cosine similarity search in PostgreSQL.",
    )
    vec_b = compute_text_embedding(
        "Vector Search at Scale in PostgreSQL",
        "Pgvector enables fast cosine similarity search in PostgreSQL databases.",
    )
    assert len(vec_a) == 64
    assert cosine_similarity(vec_a, vec_b) >= 0.85


@pytest.mark.anyio
async def test_source_crud_test_and_schedule_updates(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    create_resp = await async_client.post(
        "/api/v1/sources",
        headers=owner_auth_headers,
        json={
            "name": "Tech Dispatch RSS",
            "connector_type": "rss",
            "endpoint_url": "https://news.example.com/rss.xml",
            "poll_schedule": "*/15 * * * *",
            "poll_interval_seconds": 900,
        },
    )
    assert create_resp.status_code == 201
    source = create_resp.json()
    source_id = source["id"]
    assert source["connector_type"] == "rss"
    assert source["is_active"] is True

    list_resp = await async_client.get("/api/v1/sources", headers=owner_auth_headers)
    assert list_resp.status_code == 200
    assert any(item["id"] == source_id for item in list_resp.json())

    with patch(
        "app.modules.sources.service.fetch_source_payload",
        return_value=(200, "application/xml", SAMPLE_RSS),
    ):
        test_resp = await async_client.post(
            f"/api/v1/sources/{source_id}/test",
            headers=owner_auth_headers,
        )
    assert test_resp.status_code == 200
    test_body = test_resp.json()
    assert test_body["status"] == "ok"
    assert test_body["items_detected"] == 1

    patch_resp = await async_client.patch(
        f"/api/v1/sources/{source_id}",
        headers=owner_auth_headers,
        json={
            "poll_interval_seconds": 300,
            "poll_schedule": "*/5 * * * *",
            "is_active": False,
        },
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()
    assert patched["poll_interval_seconds"] == 300
    assert patched["is_active"] is False
    assert patched["next_poll_at"] is None

    del_resp = await async_client.delete(
        f"/api/v1/sources/{source_id}",
        headers=owner_auth_headers,
    )
    assert del_resp.status_code == 204

    get_deleted = await async_client.get(
        f"/api/v1/sources/{source_id}",
        headers=owner_auth_headers,
    )
    assert get_deleted.status_code == 404


@pytest.mark.anyio
async def test_ingestion_idempotency_raw_storage_normalization_and_dedup(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, _ = seeded_db

    rss_resp = await async_client.post(
        "/api/v1/sources",
        headers=owner_auth_headers,
        json={
            "name": "Primary RSS",
            "connector_type": "rss",
            "endpoint_url": "https://news.example.com/rss.xml",
        },
    )
    assert rss_resp.status_code == 201
    rss_id = rss_resp.json()["id"]

    atom_resp = await async_client.post(
        "/api/v1/sources",
        headers=owner_auth_headers,
        json={
            "name": "Secondary Atom",
            "connector_type": "atom",
            "endpoint_url": "https://other.example.com/atom.xml",
        },
    )
    assert atom_resp.status_code == 201
    atom_id = atom_resp.json()["id"]

    api_resp = await async_client.post(
        "/api/v1/sources",
        headers=owner_auth_headers,
        json={
            "name": "Official JSON API",
            "connector_type": "api",
            "endpoint_url": "https://api.example.com/v1/articles",
        },
    )
    assert api_resp.status_code == 201
    api_id = api_resp.json()["id"]

    # 1. Run RSS ingestion
    run1 = await async_client.post(
        f"/api/v1/sources/{rss_id}/ingest",
        headers=owner_auth_headers,
        json={"idempotency_key": "win-001", "raw_content": SAMPLE_RSS},
    )
    assert run1.status_code == 201
    assert run1.json()["fetched_count"] == 1
    assert run1.json()["new_count"] == 1
    assert run1.json()["duplicate_count"] == 0

    # 2. Repeat same idempotency_key -> prevented by DB unique constraint (409)
    dup_run = await async_client.post(
        f"/api/v1/sources/{rss_id}/ingest",
        headers=owner_auth_headers,
        json={"idempotency_key": "win-001", "raw_content": SAMPLE_RSS},
    )
    assert dup_run.status_code == 409

    # 3. Ingest Atom feed: item 1 matches exact_url, item 2 matches semantic similarity
    run2 = await async_client.post(
        f"/api/v1/sources/{atom_id}/ingest",
        headers=owner_auth_headers,
        json={"idempotency_key": "win-atom-001", "raw_content": SAMPLE_ATOM},
    )
    assert run2.status_code == 201
    assert run2.json()["fetched_count"] == 2
    assert run2.json()["new_count"] == 0
    assert run2.json()["duplicate_count"] == 2

    # 4. Ingest JSON API with identical text on a different URL -> matches text_hash
    json_payload = json.dumps(
        {
            "items": [
                {
                    "id": "api-1",
                    "title": "Vector Search at Scale",
                    "url": "https://mirror.example.com/copy-of-vector-search",
                    "content": "Pgvector enables fast cosine similarity search in PostgreSQL.",
                    "publisher": "Mirror Wire",
                    "published_at": "2026-12-21T12:00:00Z",
                }
            ]
        }
    )
    run3 = await async_client.post(
        f"/api/v1/sources/{api_id}/ingest",
        headers=owner_auth_headers,
        json={"idempotency_key": "win-api-001", "raw_content": json_payload},
    )
    assert run3.status_code == 201
    assert run3.json()["duplicate_count"] == 1

    # Verify raw payloads and normalized articles are stored separately
    raw_resp = await async_client.get(
        f"/api/v1/sources/{rss_id}/raw-payloads",
        headers=owner_auth_headers,
    )
    assert raw_resp.status_code == 200
    assert len(raw_resp.json()) == 1

    articles_resp = await async_client.get(
        "/api/v1/sources/articles",
        headers=owner_auth_headers,
    )
    assert articles_resp.status_code == 200
    articles = articles_resp.json()
    assert len(articles) == 4
    match_types = {a["duplicate_match_type"] for a in articles if a["is_duplicate"]}
    assert "exact_url" in match_types
    assert "text_hash" in match_types
    assert "semantic" in match_types

    with session_factory() as db:
        stored_raw = db.scalars(select(RawPayload)).all()
        stored_articles = db.scalars(select(NormalizedArticle)).all()
        assert len(stored_raw) == 4
        assert len(stored_articles) == 4
        assert all(a.raw_payload_id is not None for a in stored_articles)


@pytest.mark.anyio
async def test_subscription_access_control_on_sources(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed_info = seeded_db
    ws_id = uuid.UUID(str(seed_info["workspace_primary_id"]))

    with session_factory() as db:
        ws = db.scalar(select(Workspace).where(Workspace.id == ws_id))
        assert ws is not None
        ws.subscription_status = "canceled"
        db.add(ws)
        db.commit()

    resp = await async_client.post(
        "/api/v1/sources",
        headers=owner_auth_headers,
        json={
            "name": "Blocked Source",
            "connector_type": "rss",
            "endpoint_url": "https://example.com/feed.xml",
        },
    )
    assert resp.status_code == 403


def test_celery_poll_due_sources_worker(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed_info = seeded_db
    ws_id = uuid.UUID(str(seed_info["workspace_primary_id"]))
    owner_id = uuid.UUID(str(seed_info["owner_id"]))

    with session_factory() as db:
        due_src = Source(
            workspace_id=ws_id,
            created_by_id=owner_id,
            name="Due Worker Feed",
            connector_type="rss",
            endpoint_url="https://worker.example.com/rss.xml",
            poll_interval_seconds=900,
            poll_schedule="*/15 * * * *",
            is_active=True,
            config_json={},
            next_poll_at=datetime.now(UTC) - timedelta(minutes=5),
        )
        db.add(due_src)
        db.commit()

    with (
        patch("app.workers.tasks.get_session_factory", return_value=session_factory),
        patch(
            "app.modules.sources.service.fetch_source_payload",
            return_value=(200, "application/xml", SAMPLE_RSS),
        ),
    ):
        first = poll_due_sources.run()
        assert first["polled"] == 1
        assert first["skipped"] == 0

        # Calling again in the same window is a no-op because next_poll_at moved forward
        second = poll_due_sources.run()
        assert second["polled"] == 0


@pytest.mark.anyio
async def test_event_clustering_per_source_attribution_and_no_fabricated_dates(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    s1 = await async_client.post(
        "/api/v1/sources",
        headers=owner_auth_headers,
        json={
            "name": "OpenAI News",
            "connector_type": "rss",
            "endpoint_url": "https://openai.com/news/rss.xml",
        },
    )
    assert s1.status_code == 201
    src1 = s1.json()
    assert src1["source_identity"] == "openai"
    assert src1["verification_status"] == "official"

    s2 = await async_client.post(
        "/api/v1/sources",
        headers=owner_auth_headers,
        json={
            "name": "GitHub Blog",
            "connector_type": "api",
            "endpoint_url": "https://github.com/blog/feed.json",
        },
    )
    assert s2.status_code == 201
    src2 = s2.json()
    assert src2["source_identity"] == "github"
    assert src2["verification_status"] == "verified"

    rss_no_date = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>OpenAI News</title>
      <item>
        <title>OpenAI Releases Agentic SDK with Pgvector Memory</title>
        <link>https://openai.com/index/agentic-sdk</link>
        <description>
          OpenAI launched an open-source Agentic AI SDK using Pgvector and PostgreSQL.
        </description>
      </item>
    </channel></rss>"""

    api_no_date = json.dumps(
        {
            "items": [
                {
                    "id": "gh-1",
                    "title": "OpenAI Releases Agentic SDK with Pgvector Memory",
                    "url": "https://github.com/openai/agentic-sdk",
                    "content": (
                        "OpenAI launched an open-source Agentic AI SDK "
                        "using Pgvector and PostgreSQL."
                    ),
                    "publisher": "GitHub Engineering",
                }
            ]
        }
    )

    r1 = await async_client.post(
        f"/api/v1/sources/{src1['id']}/ingest",
        headers=owner_auth_headers,
        json={"idempotency_key": "cluster-1", "raw_content": rss_no_date},
    )
    assert r1.status_code == 201

    r2 = await async_client.post(
        f"/api/v1/sources/{src2['id']}/ingest",
        headers=owner_auth_headers,
        json={"idempotency_key": "cluster-2", "raw_content": api_no_date},
    )
    assert r2.status_code == 201
    assert r2.json()["duplicate_count"] == 1

    events_resp = await async_client.get(
        "/api/v1/sources/events",
        headers=owner_auth_headers,
    )
    assert events_resp.status_code == 200
    events = events_resp.json()
    assert len(events) == 1
    ev = events[0]
    assert ev["source_count"] == 2
    assert ev["article_count"] == 2
    assert ev["earliest_published_at"] is None
    assert ev["latest_published_at"] is None
    assert "Agentic AI" in ev["categories"]
    assert "OpenAI" in ev["entities"]
    assert "Pgvector" in ev["entities"]
    assert len(ev["attributions"]) == 2
    identities = {a["source_identity"] for a in ev["attributions"]}
    assert identities == {"openai", "github"}
    assert all(a["published_at"] is None for a in ev["attributions"])


@pytest.mark.anyio
async def test_source_health_repeated_failures_and_retry_history(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, _ = seeded_db
    create_resp = await async_client.post(
        "/api/v1/sources",
        headers=owner_auth_headers,
        json={
            "name": "Flaky Feed",
            "connector_type": "rss",
            "endpoint_url": "https://flaky.example.com/rss.xml",
            "max_retries": 2,
        },
    )
    assert create_resp.status_code == 201
    source_id = create_resp.json()["id"]

    with patch(
        "app.modules.sources.service.fetch_source_payload",
        side_effect=RuntimeError("503 upstream unavailable"),
    ):
        for idx in range(3):
            fail_run = await async_client.post(
                f"/api/v1/sources/{source_id}/ingest",
                headers=owner_auth_headers,
                json={"idempotency_key": f"fail-{idx}"},
            )
            assert fail_run.status_code == 201
            assert fail_run.json()["status"] == "failed"
            assert fail_run.json()["outcome"] == "failed"

    health_resp = await async_client.get(
        f"/api/v1/sources/{source_id}/health",
        headers=owner_auth_headers,
    )
    assert health_resp.status_code == 200
    health = health_resp.json()
    assert health["health_status"] == "failing"
    assert health["retry_status"] == "exhausted"
    assert health["consecutive_failures"] == 3
    assert health["total_failures"] == 3
    assert "503 upstream unavailable" in (health["last_error"] or "")

    # Now retry and succeed
    retry_resp = await async_client.post(
        f"/api/v1/sources/{source_id}/retry",
        headers=owner_auth_headers,
        json={"raw_content": SAMPLE_RSS},
    )
    assert retry_resp.status_code == 201
    retried = retry_resp.json()
    assert retried["retry_count"] == 1
    assert retried["outcome"] == "retried_success"
    assert retried["status"] == "completed"

    history_resp = await async_client.get(
        f"/api/v1/sources/{source_id}/history",
        headers=owner_auth_headers,
    )
    assert history_resp.status_code == 200
    history = history_resp.json()
    assert any(r["outcome"] == "retried_success" and r["retry_count"] == 1 for r in history)

    health_after = await async_client.get(
        f"/api/v1/sources/{source_id}/health",
        headers=owner_auth_headers,
    )
    assert health_after.status_code == 200
    assert health_after.json()["health_status"] == "healthy"
    assert health_after.json()["consecutive_failures"] == 0

    # Also verify retry_due_sources Celery task
    with session_factory() as db:
        src = db.scalar(select(Source).where(Source.id == uuid.UUID(source_id)))
        assert src is not None
        src.consecutive_failures = 1
        src.max_retries = 3
        src.next_retry_at = datetime.now(UTC) - timedelta(minutes=1)
        db.add(src)
        db.commit()

    with (
        patch("app.workers.tasks.get_session_factory", return_value=session_factory),
        patch(
            "app.modules.sources.service.fetch_source_payload",
            return_value=(200, "application/xml", SAMPLE_RSS),
        ),
    ):
        worker_res = retry_due_sources.run()
        assert worker_res["retried"] == 1
        assert worker_res["succeeded"] == 1
