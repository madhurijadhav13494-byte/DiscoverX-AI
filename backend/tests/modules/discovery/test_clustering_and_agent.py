from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from app.agents.discovery import build_discovery_agent_graph, run_discovery_graph
from app.modules.discoveries.agent import AgentExecutionLimitError
from app.modules.discoveries.models import AgentRun, DiscoveryEventHistory
from app.modules.discoveries.schemas import DiscoveryAgentLimits
from app.modules.discovery.clustering import (
    cluster_article_into_event,
    compute_text_embedding,
    pgvector_semantic_similarity,
)
from app.modules.discovery.models import DiscoveryScore, EventEntity, EventSource, TechnologyEntity
from app.modules.sources.models import EventAttribution, NormalizedArticle, Source
from app.modules.sources.normalization import compute_content_hash, sha256_hex
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker


def test_clustering_embeddings_semantic_similarity_and_langgraph_agent(
    seeded_db: tuple[sessionmaker[Session], dict[str, object]],
) -> None:
    session_factory, seed = seeded_db
    workspace_id = uuid.UUID(str(seed["workspace_primary_id"]))

    emb_a = compute_text_embedding(
        "LangGraph 1.0 Release: Stateful AI Agent Workflows with Python",
        use_sentence_transformers=False,
    )
    emb_b = compute_text_embedding(
        "LangGraph 1.0 Release: Stateful AI Agent Workflows with Python",
        use_sentence_transformers=False,
    )
    assert len(emb_a) == 64
    assert emb_a == emb_b

    with session_factory() as db:
        s1 = Source(
            workspace_id=workspace_id,
            name="Official LangChain Blog",
            connector_type="rss",
            endpoint_url="https://blog.langchain.dev/rss",
            source_identity="official_blog",
            verification_status="official",
            is_active=True,
        )
        s2 = Source(
            workspace_id=workspace_id,
            name="Community AI News",
            connector_type="rss",
            endpoint_url="https://community.example.com/rss",
            source_identity="custom_rss",
            verification_status="verified",
            is_active=True,
        )
        db.add_all([s1, s2])
        db.commit()
        db.refresh(s1)
        db.refresh(s2)

        now = datetime.now(UTC)
        a1 = NormalizedArticle(
            workspace_id=workspace_id,
            source_id=s1.id,
            canonical_url="https://blog.langchain.dev/langgraph-1-0",
            canonical_url_hash=sha256_hex("https://blog.langchain.dev/langgraph-1-0"),
            content_hash=compute_content_hash("LangGraph 1.0", "Official release"),
            title="LangGraph 1.0 Release for Agentic AI Workflows",
            content_text="Open source LangGraph SDK with Python and PostgreSQL checkpointing.",
            publisher="LangChain",
            published_at=now,
            embedding=emb_a,
        )
        a2 = NormalizedArticle(
            workspace_id=workspace_id,
            source_id=s2.id,
            canonical_url="https://community.example.com/langgraph-1-0-review",
            canonical_url_hash=sha256_hex("https://community.example.com/langgraph-1-0-review"),
            content_hash=compute_content_hash("LangGraph 1.0 Review", "Community coverage"),
            title="LangGraph 1.0 Release for Agentic AI Workflows",
            content_text="Open source LangGraph SDK with Python and PostgreSQL checkpointing.",
            publisher="Community AI",
            published_at=now,
            embedding=emb_b,
        )
        db.add_all([a1, a2])
        db.commit()
        db.refresh(a1)
        db.refresh(a2)

        event1 = cluster_article_into_event(db, article=a1, source=s1, similarity_threshold=0.80)
        similar = pgvector_semantic_similarity(
            db,
            workspace_id=workspace_id,
            query_embedding=emb_b,
            threshold=0.80,
            limit=5,
        )
        assert len(similar) == 1
        assert similar[0][0].id == event1.id

        event2 = cluster_article_into_event(db, article=a2, source=s2, similarity_threshold=0.80)
        assert event2.id == event1.id
        assert event2.source_count == 2
        assert event2.article_count == 2

        attrs = db.scalars(
            select(EventAttribution).where(EventAttribution.discovery_event_id == event1.id)
        ).all()
        event_sources = db.scalars(
            select(EventSource).where(EventSource.discovery_event_id == event1.id)
        ).all()
        assert len(attrs) == 2
        assert len(event_sources) == 2

        # Run LangGraph Discovery Agent pipeline
        compiled = build_discovery_agent_graph()
        assert compiled is not None

        output, run = run_discovery_graph(db, event=event2)
        assert run.status == "completed"
        assert run.agent_name == "discovery_agent_langgraph"
        assert run.steps_taken == 5
        assert 0.0 <= output.importance_score <= 1.0
        assert 0.0 <= output.trending_score <= 1.0
        assert 0.0 <= output.content_opportunity_score <= 1.0
        assert "authority_weight" in output.score_breakdown.importance.factors
        assert "recency_decay" in output.score_breakdown.trending.factors
        assert "topic_relevance" in output.score_breakdown.content_opportunity.factors

        persisted_score = db.scalar(
            select(DiscoveryScore).where(DiscoveryScore.discovery_event_id == event2.id)
        )
        assert persisted_score is not None
        assert persisted_score.importance_score == output.importance_score
        assert persisted_score.importance_breakdown["total"] == output.importance_score

        entity_links = db.scalars(
            select(EventEntity).where(EventEntity.discovery_event_id == event2.id)
        ).all()
        assert len(entity_links) >= 1
        tech_entities = db.scalars(select(TechnologyEntity)).all()
        assert len(tech_entities) >= 1

        history = db.scalars(
            select(DiscoveryEventHistory).where(
                DiscoveryEventHistory.discovery_event_id == event2.id,
                DiscoveryEventHistory.event_type == "scored",
            )
        ).all()
        assert len(history) == 1

        # Verify step-limit enforcement
        with pytest.raises(AgentExecutionLimitError):
            run_discovery_graph(
                db,
                event=event2,
                limits=DiscoveryAgentLimits(max_steps=2),
            )
        failed_run = db.scalar(
            select(AgentRun)
            .where(
                AgentRun.discovery_event_id == event2.id,
                AgentRun.status == "failed",
            )
            .limit(1)
        )
        assert failed_run is not None
