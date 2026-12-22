from __future__ import annotations

import json

import pytest
from app.modules.sources.normalization import (
    canonicalize_url,
    classify_discovery,
    clean_text,
    compute_content_hash,
    compute_text_embedding,
    cosine_similarity,
    extract_entities,
    parse_source_payload,
)
from app.modules.sources.schemas import _validate_http_url

RSS_PAYLOAD = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>AI Engineering Feed</title>
    <item>
      <title>LangGraph 1.0 Released</title>
      <link>https://Blog.Example.com:443/langgraph-1-0/?utm_source=hn&amp;ref=rss#top</link>
      <description>
        &lt;p&gt;Stateful &lt;b&gt;agentic&lt;/b&gt; workflows with Python.&lt;/p&gt;
      </description>
      <author>Grace Hopper</author>
      <pubDate>Mon, 21 Dec 2026 12:00:00 GMT</pubDate>
      <guid>lg-10</guid>
    </item>
    <item>
      <title>Undated Note</title>
      <link>https://blog.example.com/undated</link>
      <description>No publication date provided.</description>
    </item>
  </channel>
</rss>
"""

API_PAYLOAD = json.dumps(
    [
        {
            "id": 101,
            "title": "v2.5.0 pgvector indexing release",
            "url": "https://github.com/pgvector/pgvector/releases/tag/v2.5.0",
            "summary": "Faster HNSW index builds for PostgreSQL.",
            "published_at": "2026-12-21T08:00:00Z",
            "author": "ankane",
        }
    ]
)


def test_connectors_normalize_rss_and_api() -> None:
    rss_items = parse_source_payload(
        connector_type="rss",
        raw_body=RSS_PAYLOAD,
        default_publisher="AI Engineering Feed",
        base_url="https://blog.example.com/rss.xml",
    )
    assert len(rss_items) == 2
    assert rss_items[0].title == "LangGraph 1.0 Released"
    assert canonicalize_url(rss_items[0].url) == "https://blog.example.com/langgraph-1-0"
    assert rss_items[0].content_text == "Stateful agentic workflows with Python."
    assert rss_items[0].published_at is not None
    # Never fabricate publication dates when missing
    assert rss_items[1].published_at is None

    api_items = parse_source_payload(
        connector_type="api",
        raw_body=API_PAYLOAD,
        default_publisher="pgvector",
        base_url="https://api.github.com/repos/pgvector/pgvector/releases",
    )
    assert len(api_items) == 1
    assert "pgvector" in api_items[0].title.lower()
    assert api_items[0].author == "ankane"


def test_normalization_helpers_and_url_validation() -> None:
    assert clean_text("<div>Hello <b>World</b> &amp; AI</div>") == "Hello World & AI"
    assert (
        canonicalize_url("https://Example.COM:443/path/?utm_medium=email&b=2&a=1#frag")
        == "https://example.com/path?a=1&b=2"
    )
    assert compute_content_hash("Title", "Body") == compute_content_hash("Title", "Body")

    vec1 = compute_text_embedding("LangGraph agent workflows", "Python state graph")
    vec2 = compute_text_embedding("LangGraph agent workflows", "Python state graph")
    assert cosine_similarity(vec1, vec2) == pytest.approx(1.0, abs=1e-5)

    cats = classify_discovery("LangGraph Agentic AI Release", "Open source LLM workflow")
    assert "AI" in cats
    entities = extract_entities("Pgvector and LangGraph on Python", "FastAPI + PostgreSQL")
    assert any(e.lower() in {"pgvector", "langgraph", "python", "fastapi"} for e in entities)

    with pytest.raises(ValueError):
        _validate_http_url("ftp://example.com/feed.xml")
    with pytest.raises(ValueError):
        _validate_http_url("file:///etc/passwd")
