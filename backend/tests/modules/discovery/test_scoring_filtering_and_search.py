from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.agents.discovery import run_discovery_graph
from app.modules.discovery.api import router as discovery_api_router
from app.modules.discovery.clustering import cluster_article_into_event, compute_text_embedding
from app.modules.discovery.models import DiscoveryScore, EventEntity, EventSource
from app.modules.discovery.search import router as discovery_search_router
from app.modules.research.models import ResearchClaim, ResearchJob, ResearchReport, ResearchSource
from app.modules.sources.models import DiscoveryEvent, NormalizedArticle, Source
from app.modules.sources.normalization import compute_content_hash, sha256_hex
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


def _seed_discovery_records(
    session_factory: sessionmaker[Session],
    workspace_id: uuid.UUID,
) -> dict[str, uuid.UUID]:
    now = datetime.now(UTC)
    with session_factory() as db:
        official_src = Source(
            workspace_id=workspace_id,
            name="OpenAI Engineering Blog",
            connector_type="rss",
            endpoint_url="https://openai.com/blog/rss.xml",
            source_identity="official_blog",
            verification_status="official",
            is_active=True,
        )
        sec_src = Source(
            workspace_id=workspace_id,
            name="CloudSec Advisory",
            connector_type="rss",
            endpoint_url="https://cloudsec.example.com/feed.xml",
            source_identity="security_advisory",
            verification_status="verified",
            is_active=True,
        )
        db.add_all([official_src, sec_src])
        db.commit()
        db.refresh(official_src)
        db.refresh(sec_src)

        a1 = NormalizedArticle(
            workspace_id=workspace_id,
            source_id=official_src.id,
            canonical_url="https://openai.com/blog/agentic-sdk-2",
            canonical_url_hash=sha256_hex("https://openai.com/blog/agentic-sdk-2"),
            content_hash=compute_content_hash("Agentic SDK 2.0", "LangGraph Python SDK"),
            title="Agentic SDK 2.0 Released with LangGraph and Python",
            content_text="Open source Agentic SDK 2.0 with LangGraph, Python, and MCP tools.",
            publisher="OpenAI",
            published_at=now - timedelta(hours=1),
            embedding=compute_text_embedding(
                "Agentic SDK 2.0 Released with LangGraph and Python",
                use_sentence_transformers=False,
            ),
        )
        a2 = NormalizedArticle(
            workspace_id=workspace_id,
            source_id=official_src.id,
            canonical_url="https://openai.com/blog/agentic-evals",
            canonical_url_hash=sha256_hex("https://openai.com/blog/agentic-evals"),
            content_hash=compute_content_hash("Agentic Evals", "Benchmarking suite"),
            title="Agentic Evals Suite for LangGraph Agents",
            content_text="Evaluating Agentic AI workflows built with LangGraph and Python.",
            publisher="OpenAI",
            published_at=now - timedelta(hours=3),
            embedding=compute_text_embedding(
                "Agentic Evals Suite for LangGraph Agents",
                use_sentence_transformers=False,
            ),
        )
        a3 = NormalizedArticle(
            workspace_id=workspace_id,
            source_id=sec_src.id,
            canonical_url="https://cloudsec.example.com/kube-cve",
            canonical_url_hash=sha256_hex("https://cloudsec.example.com/kube-cve"),
            content_hash=compute_content_hash("Kubernetes Security Patch", "CVE fix"),
            title="Kubernetes Runtime Security Patch Released",
            content_text="Critical Cybersecurity patch for Kubernetes container runtimes.",
            publisher="CloudSec",
            published_at=now - timedelta(hours=6),
            embedding=compute_text_embedding(
                "Kubernetes Runtime Security Patch Released",
                use_sentence_transformers=False,
            ),
        )
        db.add_all([a1, a2, a3])
        db.commit()
        db.refresh(a1)
        db.refresh(a2)
        db.refresh(a3)

        ev1 = cluster_article_into_event(
            db, article=a1, source=official_src, similarity_threshold=0.95
        )
        ev2 = cluster_article_into_event(
            db, article=a2, source=official_src, similarity_threshold=0.95
        )
        ev3 = cluster_article_into_event(db, article=a3, source=sec_src, similarity_threshold=0.95)

        ev1.primary_category = "Agentic AI"
        ev1.categories = ["Agentic AI", "AI"]
        ev1.entities = ["LangGraph", "Python"]
        ev1.importance_score = 0.91
        ev1.trending_score = 0.88
        ev1.content_opportunity_score = 0.85

        ev2.primary_category = "Agentic AI"
        ev2.categories = ["Agentic AI", "Developer Tools"]
        ev2.entities = ["LangGraph"]
        ev2.importance_score = 0.72
        ev2.trending_score = 0.94
        ev2.content_opportunity_score = 0.78

        ev3.primary_category = "Cybersecurity"
        ev3.categories = ["Cybersecurity", "Cloud"]
        ev3.entities = ["Kubernetes"]
        ev3.importance_score = 0.55
        ev3.trending_score = 0.42
        ev3.content_opportunity_score = 0.51

        db.add_all([ev1, ev2, ev3])
        db.commit()

        run_discovery_graph(db, event=ev1)
        # Re-apply distinct scores so sorting tests have deterministic ordering
        ev1.importance_score = 0.91
        ev1.trending_score = 0.88
        ev2.importance_score = 0.72
        ev2.trending_score = 0.94
        ev3.importance_score = 0.55
        ev3.trending_score = 0.42
        db.commit()

        return {
            "ev1_id": ev1.id,
            "ev2_id": ev2.id,
            "ev3_id": ev3.id,
            "official_source_id": official_src.id,
            "sec_source_id": sec_src.id,
        }


def test_discovery_api_and_search_routers_registered() -> None:
    api_paths = {getattr(r, "path", "") for r in discovery_api_router.routes}
    assert "/api/v1/discoveries" in api_paths
    assert "/api/v1/discoveries/latest" in api_paths
    assert "/api/v1/discoveries/trending" in api_paths
    assert "/api/v1/discoveries/important" in api_paths
    assert "/api/v1/discoveries/{discovery_id}" in api_paths
    assert "/api/v1/discoveries/{discovery_id}/sources" in api_paths
    assert "/api/v1/discoveries/{discovery_id}/related" in api_paths

    search_paths = {getattr(r, "path", "") for r in discovery_search_router.routes}
    assert "/api/v1/search" in search_paths
    assert "/api/v1/search/suggestions" in search_paths


@pytest.mark.anyio
async def test_discovery_feed_filters_sources_related_and_search(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
    async_client: httpx.AsyncClient,
    owner_auth_headers: dict[str, str],
) -> None:
    session_factory, seed = seeded_db
    workspace_id = uuid.UUID(str(seed["workspace_primary_id"]))
    ids = _seed_discovery_records(session_factory, workspace_id)

    # Verify DiscoveryScore and EventSource rows were persisted by clustering
    with session_factory() as db:
        score = db.scalar(
            select(DiscoveryScore).where(DiscoveryScore.discovery_event_id == ids["ev1_id"])
        )
        assert score is not None
        assert 0.0 <= score.importance_score <= 1.0
        assert isinstance(score.importance_breakdown, dict)
        ev_source = db.scalar(
            select(EventSource).where(EventSource.discovery_event_id == ids["ev1_id"])
        )
        assert ev_source is not None
        ev_entities = list(
            db.scalars(
                select(EventEntity).where(EventEntity.discovery_event_id == ids["ev1_id"])
            ).all()
        )
        assert len(ev_entities) >= 1

    # 1. GET /api/v1/discoveries with cursor pagination
    page1 = await async_client.get("/api/v1/discoveries?limit=2", headers=owner_auth_headers)
    assert page1.status_code == 200
    p1_data = page1.json()
    assert p1_data["total_count"] == 3
    assert len(p1_data["items"]) == 2
    assert p1_data["has_more"] is True
    assert p1_data["next_cursor"] is not None

    page2 = await async_client.get(
        f"/api/v1/discoveries?limit=2&cursor={p1_data['next_cursor']}",
        headers=owner_auth_headers,
    )
    assert page2.status_code == 200
    assert len(page2.json()["items"]) == 1
    assert page2.json()["has_more"] is False

    # 2. /latest, /trending, /important sorting
    latest_resp = await async_client.get("/api/v1/discoveries/latest", headers=owner_auth_headers)
    assert latest_resp.status_code == 200
    assert latest_resp.json()["items"][0]["id"] == str(ids["ev1_id"])

    trending_resp = await async_client.get(
        "/api/v1/discoveries/trending", headers=owner_auth_headers
    )
    assert trending_resp.status_code == 200
    assert trending_resp.json()["items"][0]["id"] == str(ids["ev2_id"])

    important_resp = await async_client.get(
        "/api/v1/discoveries/important", headers=owner_auth_headers
    )
    assert important_resp.status_code == 200
    assert important_resp.json()["items"][0]["id"] == str(ids["ev1_id"])

    # 3. Filters (category, source, min_importance)
    cat_resp = await async_client.get(
        "/api/v1/discoveries?category=Cybersecurity", headers=owner_auth_headers
    )
    assert cat_resp.status_code == 200
    assert cat_resp.json()["total_count"] == 1
    assert cat_resp.json()["items"][0]["id"] == str(ids["ev3_id"])

    imp_resp = await async_client.get(
        "/api/v1/discoveries?min_importance=0.8", headers=owner_auth_headers
    )
    assert imp_resp.status_code == 200
    assert imp_resp.json()["total_count"] == 1
    assert imp_resp.json()["items"][0]["id"] == str(ids["ev1_id"])

    # 4. Detail, /{id}/sources, and /{id}/related
    detail_resp = await async_client.get(
        f"/api/v1/discoveries/{ids['ev1_id']}", headers=owner_auth_headers
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["discovery"]["id"] == str(ids["ev1_id"])

    sources_resp = await async_client.get(
        f"/api/v1/discoveries/{ids['ev1_id']}/sources", headers=owner_auth_headers
    )
    assert sources_resp.status_code == 200
    sources_data = sources_resp.json()
    assert len(sources_data) >= 1
    assert sources_data[0]["publisher"] == "OpenAI"
    assert sources_data[0]["verification_status"] == "official"

    related_resp = await async_client.get(
        f"/api/v1/discoveries/{ids['ev1_id']}/related", headers=owner_auth_headers
    )
    assert related_resp.status_code == 200
    related_ids = [item["id"] for item in related_resp.json()]
    assert str(ids["ev2_id"]) in related_ids

    # 5. Search & suggestions
    sug_resp = await async_client.get(
        "/api/v1/search/suggestions?q=Lang", headers=owner_auth_headers
    )
    assert sug_resp.status_code == 200
    assert any("LangGraph" in s["text"] for s in sug_resp.json()["suggestions"])

    search_resp = await async_client.get("/api/v1/search?q=Agentic", headers=owner_auth_headers)
    assert search_resp.status_code == 200
    assert search_resp.json()["total_count"] == 2

    filtered_search = await async_client.get(
        "/api/v1/search?q=Kubernetes&category=Cybersecurity", headers=owner_auth_headers
    )
    assert filtered_search.status_code == 200
    assert filtered_search.json()["total_count"] == 1
    assert filtered_search.json()["items"][0]["id"] == str(ids["ev3_id"])


def test_research_sources_and_claims_models_persist(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed = seeded_db
    workspace_id = uuid.UUID(str(seed["workspace_primary_id"]))
    user_id = uuid.UUID(str(seed["owner_id"]))

    with session_factory() as db:
        ev = DiscoveryEvent(
            workspace_id=workspace_id,
            title="Researchable Event",
            summary="Summary",
            primary_category="AI",
            categories=["AI"],
            entities=["PyTorch"],
        )
        db.add(ev)
        db.commit()
        db.refresh(ev)

        job = ResearchJob(
            workspace_id=workspace_id,
            discovery_event_id=ev.id,
            requested_by_user_id=user_id,
            status="completed",
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        report = ResearchReport(
            workspace_id=workspace_id,
            research_job_id=job.id,
            discovery_event_id=ev.id,
            title="Verification Report",
            overview="Overview",
            what_happened="What happened",
            why_it_matters="Why it matters",
            how_it_works="How it works",
        )
        db.add(report)
        db.commit()
        db.refresh(report)

        src = ResearchSource(
            workspace_id=workspace_id,
            research_report_id=report.id,
            research_job_id=job.id,
            discovery_event_id=ev.id,
            url="https://pytorch.org/blog/release",
            title="PyTorch Release",
            publisher="PyTorch",
            verification_status="official",
            credibility_score=0.95,
        )
        db.add(src)
        db.commit()
        db.refresh(src)

        claim = ResearchClaim(
            workspace_id=workspace_id,
            research_report_id=report.id,
            research_job_id=job.id,
            discovery_event_id=ev.id,
            claim_text="PyTorch release improves compiler throughput.",
            verification_status="verified",
            confidence=0.9,
            supporting_source_ids=[str(src.id)],
            evidence_summary="Confirmed by official release notes.",
            is_verified=True,
        )
        db.add(claim)
        db.commit()
        db.refresh(claim)

        assert src.id is not None
        assert claim.is_verified is True
        assert str(src.id) in claim.supporting_source_ids
