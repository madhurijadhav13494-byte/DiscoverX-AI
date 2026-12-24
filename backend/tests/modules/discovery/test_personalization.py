from __future__ import annotations

import uuid
from datetime import UTC, datetime

import httpx
import pytest
from app.core.config import Settings
from app.modules.discovery.models import DiscoveryAlert
from app.modules.identity import create_access_token
from app.modules.sources.models import DiscoveryEvent
from sqlalchemy.orm import Session, sessionmaker


@pytest.mark.anyio
async def test_personalization_save_dismiss_topics_preferences_alerts_and_recommendations(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed_info = seeded_db
    ws_id = seed_info["workspace_primary_id"]
    owner_id = seed_info["owner_id"]
    assert isinstance(ws_id, uuid.UUID)
    assert isinstance(owner_id, uuid.UUID)

    now = datetime.now(UTC)
    with session_factory() as db:
        ev_agentic = DiscoveryEvent(
            workspace_id=ws_id,
            title="Multi-Agent Planner Runtime Release",
            summary="Open-source multi-agent runtime for tool-using LLM workflows.",
            primary_category="Agentic AI",
            categories=["Agentic AI", "Open Source"],
            entities=["LangGraph", "OpenAI"],
            importance_score=0.85,
            trending_score=0.72,
            content_opportunity_score=0.8,
            source_count=2,
            article_count=2,
            earliest_published_at=now,
            latest_published_at=now,
        )
        ev_security = DiscoveryEvent(
            workspace_id=ws_id,
            title="Enterprise Zero-Trust Gateway Patch",
            summary="Security update for cloud gateways.",
            primary_category="Cybersecurity",
            categories=["Cybersecurity", "Cloud"],
            entities=["Cloudflare"],
            importance_score=0.65,
            trending_score=0.40,
            content_opportunity_score=0.5,
            source_count=1,
            article_count=1,
            earliest_published_at=now,
            latest_published_at=now,
        )
        ev_muted = DiscoveryEvent(
            workspace_id=ws_id,
            title="Data Warehouse Compression Benchmark",
            summary="Columnar storage benchmark results.",
            primary_category="Data Engineering",
            categories=["Data Engineering"],
            entities=["DuckDB"],
            importance_score=0.75,
            trending_score=0.60,
            content_opportunity_score=0.55,
            source_count=1,
            article_count=1,
            earliest_published_at=now,
            latest_published_at=now,
        )
        db.add_all([ev_agentic, ev_security, ev_muted])
        db.flush()

        alert = DiscoveryAlert(
            workspace_id=ws_id,
            user_id=owner_id,
            discovery_event_id=ev_agentic.id,
            topic="Agentic AI",
            title="New Agentic AI release",
            message="Multi-Agent Planner Runtime Release matched your topic.",
            priority="high",
            is_read=False,
        )
        db.add(alert)
        db.commit()
        agentic_id = ev_agentic.id
        security_id = ev_security.id
        muted_id = ev_muted.id
        alert_id = alert.id

    # Preferences get & update
    pref_get = await async_client.get(
        "/api/v1/discovery/personalization/preferences",
        headers=owner_auth_headers,
    )
    assert pref_get.status_code == 200
    assert pref_get.json()["digest_frequency"] == "daily"

    pref_put = await async_client.put(
        "/api/v1/discovery/personalization/preferences",
        headers=owner_auth_headers,
        json={
            "preferred_categories": ["Agentic AI"],
            "muted_categories": ["Data Engineering"],
            "muted_sources": [],
            "min_importance_score": 0.5,
            "digest_frequency": "realtime",
            "alerts_enabled": True,
        },
    )
    assert pref_put.status_code == 200
    assert pref_put.json()["preferred_categories"] == ["Agentic AI"]
    assert pref_put.json()["muted_categories"] == ["Data Engineering"]
    assert pref_put.json()["digest_frequency"] == "realtime"

    # Follow topic
    topic_res = await async_client.post(
        "/api/v1/discovery/personalization/topics",
        headers=owner_auth_headers,
        json={"topic": "LangGraph", "weight": 2.0},
    )
    assert topic_res.status_code == 201
    assert topic_res.json()["topic"] == "LangGraph"
    assert topic_res.json()["weight"] == 2.0

    topics_list = await async_client.get(
        "/api/v1/discovery/personalization/topics",
        headers=owner_auth_headers,
    )
    assert topics_list.status_code == 200
    assert any(item["topic"] == "LangGraph" for item in topics_list.json())

    # Save discovery & dismiss discovery
    save_res = await async_client.post(
        f"/api/v1/discovery/personalization/events/{agentic_id}/save",
        headers=owner_auth_headers,
        json={"note": "Great for deep-dive video", "tags": ["agents", "oss"]},
    )
    assert save_res.status_code == 200
    assert save_res.json()["interaction_type"] == "saved"

    saved_list = await async_client.get(
        "/api/v1/discovery/personalization/saved",
        headers=owner_auth_headers,
    )
    assert saved_list.status_code == 200
    assert len(saved_list.json()) == 1
    assert saved_list.json()[0]["discovery_event_id"] == str(agentic_id)
    assert saved_list.json()[0]["note"] == "Great for deep-dive video"

    dismiss_res = await async_client.post(
        f"/api/v1/discovery/personalization/events/{security_id}/dismiss",
        headers=owner_auth_headers,
    )
    assert dismiss_res.status_code == 200
    assert dismiss_res.json()["interaction_type"] == "dismissed"

    # Rule-based recommendations exclude dismissed & muted, boost followed topic & preferred cat
    rec_res = await async_client.get(
        "/api/v1/discovery/personalization/recommendations",
        headers=owner_auth_headers,
    )
    assert rec_res.status_code == 200
    rec_data = rec_res.json()
    rec_ids = [item["id"] for item in rec_data["items"]]
    assert str(agentic_id) in rec_ids
    assert str(security_id) not in rec_ids
    assert str(muted_id) not in rec_ids
    assert "followed_topic_boost" in rec_data["applied_rules"]
    assert "user_preference_filters" in rec_data["applied_rules"]
    assert rec_data["items"][0]["recommendation_reasons"]

    # Alerts list & mark read
    alerts_res = await async_client.get(
        "/api/v1/discovery/personalization/alerts?unread_only=true",
        headers=owner_auth_headers,
    )
    assert alerts_res.status_code == 200
    assert len(alerts_res.json()) == 1
    assert alerts_res.json()[0]["id"] == str(alert_id)

    read_res = await async_client.post(
        f"/api/v1/discovery/personalization/alerts/{alert_id}/read",
        headers=owner_auth_headers,
    )
    assert read_res.status_code == 200
    assert read_res.json()["is_read"] is True

    # Unsave & unfollow cleanup
    unsave_res = await async_client.delete(
        f"/api/v1/discovery/personalization/events/{agentic_id}/save",
        headers=owner_auth_headers,
    )
    assert unsave_res.status_code == 200
    assert unsave_res.json()["removed"] is True

    unfollow_res = await async_client.delete(
        "/api/v1/discovery/personalization/topics/LangGraph",
        headers=owner_auth_headers,
    )
    assert unfollow_res.status_code == 200
    assert unfollow_res.json()["removed"] is True


@pytest.mark.anyio
async def test_personalization_workspace_isolation_and_topic_weight_update(
    async_client: httpx.AsyncClient,
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    owner_auth_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    session_factory, seed_info = seeded_db
    ws_id = seed_info["workspace_primary_id"]
    other_ws_id = seed_info["workspace_other_id"]
    editor_id = seed_info["editor_id"]
    assert isinstance(ws_id, uuid.UUID)
    assert isinstance(other_ws_id, uuid.UUID)
    assert isinstance(editor_id, uuid.UUID)
    editor_token = create_access_token(editor_id, workspace_id=other_ws_id, settings=test_settings)
    secondary_headers = {
        "Authorization": f"Bearer {editor_token}",
        "X-Workspace-ID": str(other_ws_id),
    }

    now = datetime.now(UTC)
    with session_factory() as db:
        ev = DiscoveryEvent(
            workspace_id=ws_id,
            title="Workspace-Scoped AI Discovery",
            summary="Only visible in primary workspace.",
            primary_category="AI Systems",
            categories=["AI Systems"],
            entities=["vLLM"],
            importance_score=0.9,
            trending_score=0.8,
            content_opportunity_score=0.85,
            source_count=1,
            article_count=1,
            earliest_published_at=now,
            latest_published_at=now,
        )
        db.add(ev)
        db.commit()
        ev_id = ev.id

    # Following the same topic twice updates its weight instead of duplicating
    first = await async_client.post(
        "/api/v1/discovery/personalization/topics",
        headers=owner_auth_headers,
        json={"topic": "vLLM", "weight": 1.2},
    )
    assert first.status_code == 201
    second = await async_client.post(
        "/api/v1/discovery/personalization/topics",
        headers=owner_auth_headers,
        json={"topic": "vLLM", "weight": 3.5},
    )
    assert second.status_code == 201
    assert second.json()["weight"] == 3.5

    topics = await async_client.get(
        "/api/v1/discovery/personalization/topics",
        headers=owner_auth_headers,
    )
    assert topics.status_code == 200
    vllm_entries = [t for t in topics.json() if t["topic"] == "vLLM"]
    assert len(vllm_entries) == 1
    assert vllm_entries[0]["weight"] == 3.5

    # Secondary workspace cannot save or dismiss primary workspace's discovery event
    cross_save = await async_client.post(
        f"/api/v1/discovery/personalization/events/{ev_id}/save",
        headers=secondary_headers,
        json={"note": "Cross-tenant attempt"},
    )
    assert cross_save.status_code == 404

    cross_rec = await async_client.get(
        "/api/v1/discovery/personalization/recommendations",
        headers=secondary_headers,
    )
    assert cross_rec.status_code == 200
    assert all(item["id"] != str(ev_id) for item in cross_rec.json()["items"])
