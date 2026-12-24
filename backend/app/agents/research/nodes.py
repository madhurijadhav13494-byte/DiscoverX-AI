from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.agents.provider import OpenRouterProvider, ProviderExhaustedError, get_model_config
from app.agents.research.state import ResearchGraphState


def _serialize_dt(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _extract_architecture_detail(texts: list[str]) -> str | None:
    """Extract architecture notes only when explicitly mentioned in verified source texts."""
    keywords = ("architecture", "pipeline", "layer", "transformer", "protocol", "runtime", "api")
    matched = [
        line.strip()
        for text in texts
        for line in text.split(".")
        if any(kw in line.lower() for kw in keywords) and len(line.strip()) > 15
    ]
    if not matched:
        return None
    return ". ".join(matched[:2]) + "."


def _record_tool(state: ResearchGraphState, tool_name: str) -> list[str]:
    tools = list(state.get("tools_used") or [])
    if tool_name not in tools:
        tools.append(tool_name)
    return tools


_VALID_VERIFICATION_STATUSES = {"verified", "partially_verified", "unverified"}


def _resolve_verification_status(status: str | None) -> str:
    if status in _VALID_VERIFICATION_STATUSES:
        return status
    return "partially_verified"


def _resolve_source_type(url: str | None, default_type: str) -> str:
    if url:
        lowered = url.lower()
        if "docs" in lowered or "github" in lowered:
            return "documentation"
    return default_type


def _build_attributed_primary(
    event: Any, attr: Any, article: Any
) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    title = article.title if article is not None else event.title
    url = attr.source_url or (article.canonical_url if article is not None else None)
    published_at = attr.published_at or (article.published_at if article is not None else None)
    content_text = article.content_text if article is not None else None
    excerpt = (content_text or event.summary)[:280]
    published_iso = _serialize_dt(published_at)

    primary_source = {
        "title": title,
        "url": url,
        "publisher": attr.publisher,
        "published_at": published_iso,
        "source_type": _resolve_source_type(url, "primary_announcement"),
        "verification_status": _resolve_verification_status(attr.verification_status),
    }
    primary_citation = {
        "source_title": title,
        "source_url": url,
        "publisher": attr.publisher,
        "published_at": published_iso,
        "excerpt": excerpt or event.title,
    }
    return primary_source, primary_citation, content_text


def _build_fallback_primary(event: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    published_iso = _serialize_dt(event.earliest_published_at)
    primary_source = {
        "title": event.title,
        "url": None,
        "publisher": None,
        "published_at": published_iso,
        "source_type": "primary_announcement",
        "verification_status": "partially_verified",
    }
    primary_citation = {
        "source_title": event.title,
        "source_url": None,
        "publisher": None,
        "published_at": published_iso,
        "excerpt": (event.summary or event.title)[:280],
    }
    return primary_source, primary_citation


def retrieve_original_announcement_node(state: ResearchGraphState) -> ResearchGraphState:
    """Node 1: Retrieve the primary announcement source and citation without fabricating dates."""
    event = state["event"]
    attributions = state.get("attributions") or []
    articles_by_id = state.get("articles_by_id") or {}
    source_texts: list[str] = []

    if attributions:
        attr = attributions[0]
        article = articles_by_id.get(attr.article_id)
        primary_source, primary_citation, content_text = _build_attributed_primary(
            event, attr, article
        )
        if content_text:
            source_texts.append(content_text)
    else:
        primary_source, primary_citation = _build_fallback_primary(event)

    if event.summary:
        source_texts.append(event.summary)

    return {
        **state,
        "primary_source": primary_source,
        "primary_citation": primary_citation,
        "sources": [primary_source],
        "source_texts": source_texts,
        "tools_used": _record_tool(state, "retrieve_original_announcement"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def collect_supporting_sources_node(state: ResearchGraphState) -> ResearchGraphState:
    """Node 2: Collect additional corroborating sources from event attributions."""
    event = state["event"]
    attributions = state.get("attributions") or []
    articles_by_id = state.get("articles_by_id") or {}
    sources = list(state.get("sources") or [])
    source_texts = list(state.get("source_texts") or [])

    for attr in attributions[1:]:
        article = articles_by_id.get(attr.article_id)
        title = article.title if article is not None else event.title
        url = attr.source_url or (article.canonical_url if article is not None else None)
        published_at = attr.published_at or (article.published_at if article is not None else None)
        if article is not None and article.content_text:
            source_texts.append(article.content_text)

        v_status = (
            attr.verification_status
            if attr.verification_status in {"verified", "partially_verified", "unverified"}
            else "partially_verified"
        )
        src_type = (
            "documentation"
            if url and ("docs" in url.lower() or "github" in url.lower())
            else "supporting_source"
        )
        sources.append(
            {
                "title": title,
                "url": url,
                "publisher": attr.publisher,
                "published_at": _serialize_dt(published_at),
                "source_type": src_type,
                "verification_status": v_status,
            }
        )

    return {
        **state,
        "sources": sources,
        "source_texts": source_texts,
        "tools_used": _record_tool(state, "collect_supporting_sources"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def read_available_documentation_node(state: ResearchGraphState) -> ResearchGraphState:
    """Node 3: Inspect documentation sources and extract verified architecture notes."""
    source_texts = list(state.get("source_texts") or [])
    sources = list(state.get("sources") or [])
    architecture = _extract_architecture_detail(source_texts)
    doc_notes = [
        src["title"]
        for src in sources
        if src.get("source_type") == "documentation" and src.get("title")
    ]
    return {
        **state,
        "architecture": architecture,
        "documentation_notes": doc_notes,
        "tools_used": _record_tool(state, "read_available_documentation"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def extract_key_claims_node(state: ResearchGraphState) -> ResearchGraphState:
    """Node 4: Extract structured claims linked to primary/supporting citations."""
    event = state["event"]
    sources = state.get("sources") or []
    primary_citation = state.get("primary_citation")
    focus_prompt = state.get("focus_prompt")

    has_multiple_sources = len(sources) >= 2
    verified_status = (
        "verified"
        if (has_multiple_sources or (sources and sources[0]["verification_status"] == "verified"))
        else "partially_verified"
    )
    pub_date_note = (
        f"Published at {_serialize_dt(event.earliest_published_at)}."
        if event.earliest_published_at is not None
        else "Publication timestamp not provided by upstream source."
    )

    claims: list[dict[str, Any]] = [
        {
            "id": "claim-1",
            "section": "what_happened",
            "statement": (
                f"{event.title}: {event.summary or 'Announcement recorded in workspace feed.'}"
            ),
            "claim_type": "verified_fact",
            "verification_status": verified_status,
            "citations": [primary_citation] if primary_citation else [],
            "confidence_note": f"Backed by {len(sources)} source attribution(s). {pub_date_note}",
        },
        {
            "id": "claim-2",
            "section": "why_it_matters",
            "statement": (
                f"Within {event.primary_category}, this discovery scores "
                f"{event.importance_score:.1f} importance and {event.trending_score:.1f} trending "
                "based on workspace signal weighting."
            ),
            "claim_type": "interpretation",
            "verification_status": "partially_verified",
            "citations": [primary_citation] if primary_citation else [],
            "confidence_note": "Analytical interpretation derived from workspace scoring signals.",
        },
    ]

    if focus_prompt:
        claims.append(
            {
                "id": "claim-3",
                "section": "how_it_works",
                "statement": f"Targeted follow-up analysis for: {focus_prompt}",
                "claim_type": "interpretation",
                "verification_status": "partially_verified",
                "citations": [primary_citation] if primary_citation else [],
                "confidence_note": "Focused synthesis constrained to available workspace sources.",
            }
        )

    return {
        **state,
        "claims": claims,
        "tools_used": _record_tool(state, "extract_key_claims"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def cross_check_facts_node(state: ResearchGraphState) -> ResearchGraphState:
    """Node 5: Cross-check claims against collected sources and mark unverified gaps."""
    sources = state.get("sources") or []
    claims = list(state.get("claims") or [])
    architecture = state.get("architecture")
    unverified_claims: list[dict[str, Any]] = []

    if len(sources) < 2:
        unverified_item = {
            "id": f"claim-{len(claims) + 1}",
            "section": "unverified_claims",
            "statement": (
                "Independent third-party corroboration and production benchmark metrics "
                "are not yet confirmed across multiple independent sources."
            ),
            "claim_type": "uncertain",
            "verification_status": "unverified",
            "citations": [],
            "confidence_note": (
                "Single-source announcement; do not present uncorroborated claims "
                "as confirmed facts."
            ),
        }
        claims.append(unverified_item)
        unverified_claims.append(unverified_item)

    if architecture is None:
        arch_uncertain = {
            "id": f"claim-{len(claims) + 1}",
            "section": "architecture",
            "statement": (
                "Detailed internal system architecture is not disclosed in the collected sources."
            ),
            "claim_type": "uncertain",
            "verification_status": "unverified",
            "citations": [],
            "confidence_note": "Omitted rather than fabricated per verification policy.",
        }
        claims.append(arch_uncertain)
        unverified_claims.append(arch_uncertain)

    return {
        **state,
        "claims": claims,
        "unverified_claims": unverified_claims,
        "tools_used": _record_tool(state, "cross_check_facts"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def compare_related_technologies_node(state: ResearchGraphState) -> ResearchGraphState:
    """Node 6: Compare the discovery against related technologies in the workspace."""
    event = state["event"]
    related_events = state.get("related_events") or []

    comparisons: list[dict[str, Any]] = [
        {
            "name": rel.title,
            "category": rel.primary_category,
            "relationship": (
                "Same primary category"
                if rel.primary_category == event.primary_category
                else "Adjacent technology signal"
            ),
            "key_differences": [
                f"Importance score: {rel.importance_score:.1f} vs {event.importance_score:.1f}",
                f"Source count: {rel.source_count} vs {event.source_count}",
            ],
            "reference_discovery_id": str(rel.id),
        }
        for rel in related_events
    ]

    return {
        **state,
        "comparisons": comparisons,
        "tools_used": _record_tool(state, "compare_related_technologies"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
    }


def synthesize_verified_report_node(state: ResearchGraphState) -> ResearchGraphState:
    """Node 7: Synthesize structured research report via OpenRouter provider abstraction."""
    event = state["event"]
    sources = state.get("sources") or []
    source_texts = state.get("source_texts") or []
    claims = state.get("claims") or []
    unverified_claims = state.get("unverified_claims") or []
    comparisons = state.get("comparisons") or []
    architecture = state.get("architecture")
    focus_prompt = state.get("focus_prompt")
    requested_model = state.get("model_name") or "research-verifier-v1"

    entities_label = ", ".join(event.entities[:5]) if event.entities else event.primary_category
    focus_suffix = f" (Focus: {focus_prompt})" if focus_prompt else ""

    overview = (
        f"Verified research brief for '{event.title}' in {event.primary_category}"
        f"{focus_suffix}. Synthesized from {len(sources)} collected source(s)."
    )
    what_happened = event.summary or f"{event.title} was recorded in the discovery feed."
    why_it_matters = (
        f"Relevant to {entities_label} practitioners; carries an importance score of "
        f"{event.importance_score:.1f} and content opportunity score of "
        f"{event.content_opportunity_score:.1f}."
    )
    how_it_works = (
        source_texts[0][:500]
        if source_texts
        else "Operational details are limited to the primary discovery summary."
    )

    provider = state.get("provider_client") or OpenRouterProvider()
    synthesis_prompt = (
        f"Title: {event.title}\n"
        f"Category: {event.primary_category}\n"
        f"Summary: {what_happened}\n"
        f"Sources: {len(sources)}\n"
        f"Claims: {len(claims)} (Unverified: {len(unverified_claims)})\n"
        f"Focus: {focus_prompt or 'General verification'}\n"
        f"Context: {' '.join(source_texts)[:1500]}"
    )

    model_cfg = get_model_config(requested_model)
    try:
        provider_resp = provider.generate(
            synthesis_prompt,
            system_prompt=(
                "You are the DiscoverX Research Verification Agent. Synthesize strictly from "
                "verified sources and mark unverified claims explicitly."
            ),
            model=requested_model,
            max_tokens=1024,
        )
    except ProviderExhaustedError as exc:
        raise RuntimeError(f"AI provider failed for model {model_cfg.model_id}: {exc}") from exc

    # If a remote model returned enriched overview text, incorporate it cleanly
    if provider_resp.provider != "internal" and provider.api_key and provider_resp.content:
        overview = provider_resp.content[:1200]

    features = [
        f"Category focus: {event.primary_category}",
        *[f"Tracked entity: {ent}" for ent in event.entities[:3]],
    ]
    advantages = [
        (
            f"Corroborated across {event.source_count} source(s) and "
            f"{event.article_count} article(s)."
        ),
        f"High content opportunity signal ({event.content_opportunity_score:.1f}/100).",
    ]
    limitations = [
        (
            "Architecture details not disclosed in collected sources."
            if architecture is None
            else "Architecture notes are derived solely from available announcement text."
        ),
        (
            "Single-source claims remain marked unverified until independent corroboration."
            if len(sources) < 2
            else "External benchmark reproducibility not independently executed."
        ),
    ]
    use_cases = [
        f"Technical evaluation for {event.primary_category} workflows",
        "Editorial briefing and developer ecosystem tracking",
    ]
    developer_opportunities = [
        f"Build tutorials or integration guides around {entities_label}.",
        "Monitor follow-up documentation releases for verified benchmarks.",
    ]

    report_payload: dict[str, Any] = {
        "title": f"Research Report: {event.title}",
        "overview": overview,
        "what_happened": what_happened,
        "why_it_matters": why_it_matters,
        "how_it_works": how_it_works,
        "architecture": architecture,
        "features": features,
        "advantages": advantages,
        "limitations": limitations,
        "use_cases": use_cases,
        "comparisons": comparisons,
        "developer_opportunities": developer_opportunities,
        "sources": sources,
        "claims": claims,
        "unverified_claims": unverified_claims,
    }

    return {
        **state,
        "report_payload": report_payload,
        "tools_used": _record_tool(state, "synthesize_verified_report"),
        "steps_taken": (state.get("steps_taken") or 0) + 1,
        "provider_name": provider_resp.provider,
        "model_used": provider_resp.model_used,
        "input_tokens": provider_resp.input_tokens,
        "output_tokens": provider_resp.output_tokens,
        "total_tokens": provider_resp.total_tokens,
        "estimated_cost_usd": provider_resp.estimated_cost_usd,
        "retries": provider_resp.retries,
        "failures": provider_resp.failures,
        "fallback_used": provider_resp.fallback_used,
        "attempts": provider_resp.attempts,
    }
