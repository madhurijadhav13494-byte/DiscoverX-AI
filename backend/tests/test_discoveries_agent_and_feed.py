from __future__ import annotations

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from app.modules.discoveries.agent import (
    APPROVED_DISCOVERY_TOOLS,
    AgentExecutionLimitError,
    run_discovery_agent_for_event,
)
from app.modules.discoveries.models import AgentRun, DiscoveryEventHistory
from app.modules.discoveries.schemas import DISCOVERY_CATEGORIES, DiscoveryAgentLimits
from app.modules.sources.models import DiscoveryEvent
from sqlalchemy import select

RSS_OPENAI_AGENTS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>OpenAI Engineering</title>
    <item>
      <title>Agentic AI SDK Release for Autonomous Multi-Agent Workflows</title>
      <link>https://openai.com/blog/agentic-sdk-2026</link>
      <description>
        OpenAI launched an open source Agentic AI SDK with tool use and Python support.
      </description>
      <pubDate>Mon, 21 Dec 2026 12:00:00 GMT</pubDate>
      <guid>oa-agent-1</guid>
    </item>
    <item>
      <title>Multi-Agent Benchmark Evaluation Guide</title>
      <link>https://openai.com/blog/multi-agent-benchmark</link>
      <description>
        A developer tutorial and benchmark comparing Agentic AI orchestration
        with Claude and Gemini.
      </description>
      <pubDate>Sun, 20 Dec 2026 10:00:00 GMT</pubDate>
      <guid>oa-agent-2</guid>
    </item>
  </channel>
</rss>
"""

RSS_SECURITY = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Cloud Security Feed</title>
    <item>
      <title>Critical Kubernetes CVE Vulnerability Patched</title>
      <link>https://security.example.com/advisories/k8s-cve-2026</link>
      <description>
        Cybersecurity zero-day vulnerability in Kubernetes auth and Docker encryption.
      </description>
      <pubDate>Sat, 19 Dec 2026 08:00:00 GMT</pubDate>
      <guid>sec-1</guid>
    </item>
  </channel>
</rss>
"""


async def _ingest_rss(
    async_client: httpx.AsyncClient,
    headers: dict[str, str],
    *,
    name: str,
    endpoint_url: str,
    raw_content: str,
    idem_key: str,
) -> str:
    src_resp = await async_client.post(
        "/api/v1/sources",
        headers=headers,
        json={
            "name": name,
            "connector_type": "rss",
            "endpoint_url": endpoint_url,
            "poll_schedule": "*/15 * * * *",
            "poll_interval_seconds": 900,
        },
    )
    assert src_resp.status_code == 201
    source_id = src_resp.json()["id"]

    ingest_resp = await async_client.post(
        f"/api/v1/sources/{source_id}/ingest",
        headers=headers,
        json={"idempotency_key": idem_key, "raw_content": raw_content},
    )
    assert ingest_resp.status_code == 201
    assert ingest_resp.json()["new_count"] >= 1
    return source_id


@pytest.mark.anyio
async def test_discovery_agent_classification_scoring_limits_and_cost(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[object, dict[str, object]],
) -> None:
    await _ingest_rss(
        async_client,
        owner_auth_headers,
        name="OpenAI Official",
        endpoint_url="https://openai.com/rss.xml",
        raw_content=RSS_OPENAI_AGENTS,
        idem_key="agent-test-1",
    )

    feed_resp = await async_client.get("/api/v1/discoveries", headers=owner_auth_headers)
    assert feed_resp.status_code == 200
    body = feed_resp.json()
    assert body["total_count"] == 2
    first_card = body["items"][0]

    assert first_card["primary_category"] in DISCOVERY_CATEGORIES
    assert "Agentic AI" in first_card["categories"]
    assert "OpenAI" in first_card["entities"]
    assert 0.0 <= first_card["importance_score"] <= 1.0
    assert 0.0 <= first_card["trending_score"] <= 1.0
    assert 0.0 <= first_card["content_opportunity_score"] <= 1.0

    breakdown = first_card["score_breakdown"]
    assert "importance" in breakdown
    assert "trending" in breakdown
    assert "content_opportunity" in breakdown
    assert "factors" in breakdown["importance"]
    assert "explanation" in breakdown["importance"]

    session_factory, _ = seeded_db
    with session_factory() as db:  # type: ignore[operator]
        event = db.scalar(
            select(DiscoveryEvent).where(DiscoveryEvent.id == uuid.UUID(first_card["id"]))
        )
        assert event is not None
        runs = list(
            db.scalars(select(AgentRun).where(AgentRun.discovery_event_id == event.id)).all()
        )
        assert len(runs) >= 1
        run = runs[0]
        assert run.status == "completed"
        assert set(run.tools_used).issubset(set(APPROVED_DISCOVERY_TOOLS))
        assert run.steps_taken == len(APPROVED_DISCOVERY_TOOLS)
        assert run.input_tokens > 0
        assert run.output_tokens > 0
        assert run.estimated_cost_usd > 0.0

        # Verify step limit enforcement records a failed run
        with pytest.raises(AgentExecutionLimitError, match="Step limit exceeded"):
            run_discovery_agent_for_event(
                db,
                event=event,
                limits=DiscoveryAgentLimits(max_steps=2, max_tokens=4096, timeout_seconds=30),
            )
        failed_run = db.scalar(
            select(AgentRun)
            .where(AgentRun.discovery_event_id == event.id, AgentRun.status == "failed")
            .order_by(AgentRun.started_at.desc())
        )
        assert failed_run is not None
        assert "Step limit exceeded" in (failed_run.error_message or "")


@pytest.mark.anyio
async def test_discoveries_feed_filters_cursor_pagination_and_detail(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
    seeded_db: tuple[object, dict[str, object]],
) -> None:
    openai_source_id = await _ingest_rss(
        async_client,
        owner_auth_headers,
        name="OpenAI Blog",
        endpoint_url="https://openai.com/feed.xml",
        raw_content=RSS_OPENAI_AGENTS,
        idem_key="feed-oa-1",
    )
    sec_source_id = await _ingest_rss(
        async_client,
        owner_auth_headers,
        name="Security Feed",
        endpoint_url="https://security.example.com/feed.xml",
        raw_content=RSS_SECURITY,
        idem_key="feed-sec-1",
    )

    # 1. Cursor pagination (limit=2 over 3 events)
    page1 = await async_client.get("/api/v1/discoveries?limit=2", headers=owner_auth_headers)
    assert page1.status_code == 200
    p1_data = page1.json()
    assert p1_data["total_count"] == 3
    assert len(p1_data["items"]) == 2
    assert p1_data["has_more"] is True
    assert p1_data["next_cursor"] is not None

    for card in p1_data["items"]:
        assert card["source_url"]
        assert card["publisher"]
        assert card["published_at"]
        assert card["verification_status"] in {"official", "verified", "unverified"}

    page2 = await async_client.get(
        f"/api/v1/discoveries?limit=2&cursor={p1_data['next_cursor']}",
        headers=owner_auth_headers,
    )
    assert page2.status_code == 200
    p2_data = page2.json()
    assert len(p2_data["items"]) == 1
    assert p2_data["has_more"] is False
    assert p2_data["next_cursor"] is None

    # 2. Category filter
    sec_cat = await async_client.get(
        "/api/v1/discoveries?category=Cybersecurity", headers=owner_auth_headers
    )
    assert sec_cat.status_code == 200
    assert sec_cat.json()["total_count"] == 1
    assert "Kubernetes" in sec_cat.json()["items"][0]["title"]

    # 3. Source filter (by source_id and by source name)
    by_src_id = await async_client.get(
        f"/api/v1/discoveries?source_id={sec_source_id}", headers=owner_auth_headers
    )
    assert by_src_id.status_code == 200
    assert by_src_id.json()["total_count"] == 1

    by_src_identity = await async_client.get(
        "/api/v1/discoveries?source=openai", headers=owner_auth_headers
    )
    assert by_src_identity.status_code == 200
    assert by_src_identity.json()["total_count"] == 2
    assert openai_source_id != sec_source_id

    # 4. Date filter
    date_filtered = await async_client.get(
        "/api/v1/discoveries?date_from=2026-12-21T00:00:00Z",
        headers=owner_auth_headers,
    )
    assert date_filtered.status_code == 200
    assert date_filtered.json()["total_count"] == 1

    # 5. Min importance filter
    min_imp = await async_client.get(
        "/api/v1/discoveries?min_importance=0.6", headers=owner_auth_headers
    )
    assert min_imp.status_code == 200
    assert all(item["importance_score"] >= 0.6 for item in min_imp.json()["items"])

    # 6. Followed topics & followed_only filter
    follow_resp = await async_client.post(
        "/api/v1/discoveries/topics/followed",
        headers=owner_auth_headers,
        json={"topic": "Kubernetes"},
    )
    assert follow_resp.status_code == 201
    followed_list = await async_client.get(
        "/api/v1/discoveries/topics/followed", headers=owner_auth_headers
    )
    assert followed_list.status_code == 200
    assert any(t["topic"] == "Kubernetes" for t in followed_list.json())

    followed_feed = await async_client.get(
        "/api/v1/discoveries?followed_only=true", headers=owner_auth_headers
    )
    assert followed_feed.status_code == 200
    assert followed_feed.json()["total_count"] == 1
    assert "Kubernetes" in followed_feed.json()["items"][0]["title"]

    # 7. Latest / Trending / Important endpoints
    for endpoint in ("latest", "trending", "important"):
        r = await async_client.get(f"/api/v1/discoveries/{endpoint}", headers=owner_auth_headers)
        assert r.status_code == 200
        assert r.json()["total_count"] == 3

    # 8. Discovery Detail view: source links, related announcements, event history
    target_id = p1_data["items"][0]["id"]
    detail_resp = await async_client.get(
        f"/api/v1/discoveries/{target_id}", headers=owner_auth_headers
    )
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["discovery"]["id"] == target_id
    assert len(detail["discovery"]["attributions"]) >= 1
    assert len(detail["related_announcements"]) >= 1
    assert len(detail["event_history"]) >= 2
    assert detail["latest_agent_run"] is not None
    assert detail["latest_agent_run"]["status"] == "completed"

    # Re-analyze appends history
    analyze_resp = await async_client.post(
        f"/api/v1/discoveries/{target_id}/analyze", headers=owner_auth_headers
    )
    assert analyze_resp.status_code == 200
    assert len(analyze_resp.json()["event_history"]) > len(detail["event_history"])

    session_factory, _ = seeded_db
    with session_factory() as db:  # type: ignore[operator]
        hist_count = len(
            db.scalars(
                select(DiscoveryEventHistory).where(
                    DiscoveryEventHistory.discovery_event_id == uuid.UUID(target_id)
                )
            ).all()
        )
        assert hist_count == len(analyze_resp.json()["event_history"])
        assert datetime.now(UTC).year >= 2026


@pytest.mark.anyio
async def test_search_with_suggestions_and_save_dismiss_personalization(
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    await _ingest_rss(
        async_client,
        owner_auth_headers,
        name="OpenAI Official",
        endpoint_url="https://openai.com/rss.xml",
        raw_content=RSS_OPENAI_AGENTS,
        idem_key="search-pers-1",
    )
    await _ingest_rss(
        async_client,
        owner_auth_headers,
        name="Cloud Security",
        endpoint_url="https://security.example.com/rss.xml",
        raw_content=RSS_SECURITY,
        idem_key="search-pers-2",
    )

    # 1. Partial query suggestions
    sug_resp = await async_client.get(
        "/api/v1/search/suggestions?q=Agent",
        headers=owner_auth_headers,
    )
    assert sug_resp.status_code == 200
    sug_body = sug_resp.json()
    assert sug_body["query"] == "Agent"
    assert len(sug_body["suggestions"]) >= 1
    assert any("Agent" in s["text"] for s in sug_body["suggestions"])

    # 2. Search returns matching discoveries
    search_resp = await async_client.get(
        "/api/v1/search?q=Agentic",
        headers=owner_auth_headers,
    )
    assert search_resp.status_code == 200
    search_body = search_resp.json()
    assert search_body["total_count"] == 2
    assert all(
        "Agent" in item["title"] or "Agent" in item["summary"] for item in search_body["items"]
    )

    sdk_item = next(i for i in search_body["items"] if "SDK" in i["title"])
    bench_item = next(i for i in search_body["items"] if "Benchmark" in i["title"])

    # Fetch security item id
    sec_search = await async_client.get(
        "/api/v1/search?q=Kubernetes",
        headers=owner_auth_headers,
    )
    assert sec_search.status_code == 200
    assert sec_search.json()["total_count"] == 1
    sec_id = sec_search.json()["items"][0]["id"]

    # 3. Save an Agentic AI / OpenAI discovery and dismiss the Kubernetes discovery
    save_resp = await async_client.post(
        f"/api/v1/discoveries/{sdk_item['id']}/save",
        headers=owner_auth_headers,
    )
    assert save_resp.status_code == 200
    assert save_resp.json()["interaction_type"] == "saved"

    dismiss_resp = await async_client.post(
        f"/api/v1/discoveries/{sec_id}/dismiss",
        headers=owner_auth_headers,
    )
    assert dismiss_resp.status_code == 200
    assert dismiss_resp.json()["interaction_type"] == "dismissed"

    # 4. Dismissed item is excluded from default feed and search
    feed_resp = await async_client.get("/api/v1/discoveries", headers=owner_auth_headers)
    assert feed_resp.status_code == 200
    feed_ids = [i["id"] for i in feed_resp.json()["items"]]
    assert sec_id not in feed_ids
    assert sdk_item["id"] in feed_ids

    saved_only_resp = await async_client.get(
        "/api/v1/discoveries?saved_only=true", headers=owner_auth_headers
    )
    assert saved_only_resp.status_code == 200
    assert saved_only_resp.json()["total_count"] == 1
    assert saved_only_resp.json()["items"][0]["id"] == sdk_item["id"]
    assert saved_only_resp.json()["items"][0]["user_interaction"] == "saved"

    # 5. Personalized recommendations boost related OpenAI/Agentic items and exclude dismissed
    rec_resp = await async_client.get("/api/v1/discoveries/recommended", headers=owner_auth_headers)
    assert rec_resp.status_code == 200
    rec_items = rec_resp.json()["items"]
    assert all(i["id"] != sec_id for i in rec_items)
    bench_rec = next(i for i in rec_items if i["id"] == bench_item["id"])
    assert bench_rec["recommendation_score"] is not None
    assert len(bench_rec["recommendation_reasons"]) >= 1
