from __future__ import annotations

import hashlib
import html
import json
import math
import re
import urllib.parse
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from defusedxml import ElementTree

from app.modules.sources.models import EMBEDDING_DIMENSIONS

TRACKING_QUERY_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
        "ref",
        "mc_cid",
        "mc_eid",
    }
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


@dataclass(frozen=True)
class ParsedFeedItem:
    """Intermediate representation of an item parsed from RSS, Atom, or JSON API."""

    external_id: str | None
    url: str
    title: str
    content_text: str
    publisher: str
    author: str | None
    published_at: datetime | None
    raw_fragment: str


def canonicalize_url(raw_url: str) -> str:
    """Normalize a URL by stripping tracking params, fragments, ports, and trailing slash."""
    cleaned = raw_url.strip()
    parsed = urllib.parse.urlsplit(cleaned)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()

    if netloc.endswith(":80") and scheme == "http":
        netloc = netloc[:-3]
    elif netloc.endswith(":443") and scheme == "https":
        netloc = netloc[:-4]

    path = parsed.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    query_pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=False)
    filtered_pairs = sorted(
        (k, v) for k, v in query_pairs if k.lower() not in TRACKING_QUERY_PARAMS
    )
    query = urllib.parse.urlencode(filtered_pairs)
    return urllib.parse.urlunsplit((scheme, netloc, path, query, ""))


def sha256_hex(value: str) -> str:
    """Return SHA-256 hex digest of a UTF-8 string."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def clean_text(raw: str | None) -> str:
    """Unescape HTML entities, strip HTML tags, and collapse whitespace."""
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    stripped = _HTML_TAG_RE.sub(" ", unescaped)
    return _WHITESPACE_RE.sub(" ", stripped).strip()


def compute_content_hash(title: str, content_text: str) -> str:
    """Compute a normalized text hash for exact-text duplicate detection."""
    normalized = f"{clean_text(title).lower()}::{clean_text(content_text).lower()}"
    return sha256_hex(normalized)


def parse_timestamp(raw: str | None) -> datetime | None:
    """Parse ISO 8601 or RFC 2822 timestamps into UTC-aware datetime."""
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        iso_candidate = text.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_candidate)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def compute_text_embedding(title: str, content_text: str) -> list[float]:
    """Compute a deterministic L2-normalized 64-dim hashing embedding for semantic similarity."""
    combined = f"{clean_text(title).lower()} {clean_text(content_text).lower()}".strip()
    tokens = _TOKEN_RE.findall(combined)
    vec = [0.0] * EMBEDDING_DIMENSIONS

    if not tokens:
        vec[0] = 1.0
        return vec

    for idx, token in enumerate(tokens):
        features = [token]
        if idx + 1 < len(tokens):
            features.append(f"{token}_{tokens[idx + 1]}")
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[bucket] += sign

    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        vec[0] = 1.0
        return vec
    return [round(v / norm, 6) for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(elem: Any, *names: str) -> str:
    wanted = {n.lower() for n in names}
    for child in elem:
        if _strip_ns(child.tag) in wanted and child.text:
            return child.text.strip()
    return ""


def _parse_rss_channel(
    channel: Any, *, default_publisher: str, base_url: str
) -> list[ParsedFeedItem]:
    feed_title = clean_text(_child_text(channel, "title")) or default_publisher
    items: list[ParsedFeedItem] = []
    for entry in channel:
        if _strip_ns(entry.tag) != "item":
            continue
        link = _child_text(entry, "link") or base_url
        title = clean_text(_child_text(entry, "title")) or "Untitled"
        content = clean_text(_child_text(entry, "encoded", "description", "summary"))
        guid = _child_text(entry, "guid") or link
        author = clean_text(_child_text(entry, "author", "creator")) or None
        pub_date = parse_timestamp(_child_text(entry, "pubDate", "published", "updated"))
        items.append(
            ParsedFeedItem(
                external_id=guid,
                url=link,
                title=title,
                content_text=content,
                publisher=feed_title,
                author=author,
                published_at=pub_date,
                raw_fragment=ElementTree.tostring(entry, encoding="unicode"),
            )
        )
    return items


def _extract_atom_link(entry: Any, base_url: str) -> str:
    link = ""
    for child in entry:
        if _strip_ns(child.tag) != "link":
            continue
        href = child.attrib.get("href", "").strip()
        rel = child.attrib.get("rel", "alternate").strip()
        if href and (rel == "alternate" or not link):
            link = href
        elif child.text and not link:
            link = child.text.strip()
    return link or base_url


def _extract_atom_author(entry: Any) -> str | None:
    for child in entry:
        if _strip_ns(child.tag) == "author":
            author = clean_text(_child_text(child, "name")) or clean_text(child.text)
            return author or None
    return None


def _parse_atom_feed(root: Any, *, default_publisher: str, base_url: str) -> list[ParsedFeedItem]:
    feed_title = clean_text(_child_text(root, "title")) or default_publisher
    items: list[ParsedFeedItem] = []
    for entry in root:
        if _strip_ns(entry.tag) != "entry":
            continue
        link = _extract_atom_link(entry, base_url)
        title = clean_text(_child_text(entry, "title")) or "Untitled"
        content = clean_text(_child_text(entry, "content", "summary"))
        entry_id = _child_text(entry, "id") or link
        author = _extract_atom_author(entry)
        pub_date = parse_timestamp(_child_text(entry, "published", "updated"))
        items.append(
            ParsedFeedItem(
                external_id=entry_id,
                url=link,
                title=title,
                content_text=content,
                publisher=feed_title,
                author=author,
                published_at=pub_date,
                raw_fragment=ElementTree.tostring(entry, encoding="unicode"),
            )
        )
    return items


def _parse_rss_or_atom(
    raw_body: str, *, default_publisher: str, base_url: str
) -> list[ParsedFeedItem]:
    root = ElementTree.fromstring(raw_body)
    root_name = _strip_ns(root.tag)

    if root_name == "rss" or root.find("channel") is not None:
        channel = root.find("channel") if root_name == "rss" else root
        if channel is None:
            return []
        return _parse_rss_channel(channel, default_publisher=default_publisher, base_url=base_url)

    if root_name == "feed":
        return _parse_atom_feed(root, default_publisher=default_publisher, base_url=base_url)

    return []


def _extract_json_records(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    for key in ("items", "articles", "entries", "data", "results"):
        val = data.get(key)
        if val:
            return list(val) if isinstance(val, list) else [val]
    return [data]


def _first_record_value(record: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        val = record.get(key)
        if val:
            return val
    return None


def _parse_json_record(
    record: dict[str, Any], *, default_publisher: str, base_url: str
) -> ParsedFeedItem:
    url = str(_first_record_value(record, ("url", "link", "canonical_url")) or base_url).strip()
    title = clean_text(str(_first_record_value(record, ("title", "headline")) or "Untitled"))
    content = clean_text(
        str(
            _first_record_value(record, ("content", "content_text", "summary", "description")) or ""
        )
    )
    publisher = (
        clean_text(str(_first_record_value(record, ("publisher", "source")) or ""))
        or default_publisher
    )
    author_raw = record.get("author")
    author = clean_text(str(author_raw)) if author_raw else None
    published_at = parse_timestamp(
        str(_first_record_value(record, ("published_at", "pubDate", "created_at")) or "")
    )
    ext_id = record.get("id") or record.get("external_id") or url
    return ParsedFeedItem(
        external_id=str(ext_id) if ext_id is not None else None,
        url=url,
        title=title,
        content_text=content,
        publisher=publisher,
        author=author or None,
        published_at=published_at,
        raw_fragment=json.dumps(record, sort_keys=True),
    )


def _parse_json_api(
    raw_body: str, *, default_publisher: str, base_url: str
) -> list[ParsedFeedItem]:
    data: Any = json.loads(raw_body)
    records = _extract_json_records(data)
    return [
        _parse_json_record(record, default_publisher=default_publisher, base_url=base_url)
        for record in records
        if isinstance(record, dict)
    ]


def parse_source_payload(
    connector_type: str,
    raw_body: str,
    *,
    default_publisher: str,
    base_url: str,
) -> list[ParsedFeedItem]:
    """Parse RSS, Atom, or JSON API payloads into normalized intermediate items."""
    if connector_type in ("rss", "atom"):
        return _parse_rss_or_atom(raw_body, default_publisher=default_publisher, base_url=base_url)
    if connector_type == "api":
        return _parse_json_api(raw_body, default_publisher=default_publisher, base_url=base_url)
    raise ValueError(f"Unsupported connector_type: {connector_type}")


INITIAL_CATEGORIES: tuple[str, ...] = (
    "AI",
    "Machine Learning",
    "Generative AI",
    "Agentic AI",
    "LLMs",
    "Developer Tools",
    "Open Source",
    "Data Engineering",
    "Cloud",
    "Cybersecurity",
    "Research",
    "Technology Startups",
)

_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Agentic AI": ("agentic", "autonomous agent", "ai agent", "agents", "multi-agent", "tool use"),
    "LLMs": ("llm", "large language model", "gpt", "claude", "gemini", "llama", "mistral"),
    "Generative AI": ("generative ai", "diffusion", "text-to-image", "text-to-video", "multimodal"),
    "Machine Learning": (
        "machine learning",
        "neural network",
        "training",
        "fine-tuning",
        "embedding",
        "vector",
        "inference",
        "pytorch",
        "tensorflow",
    ),
    "Developer Tools": (
        "sdk",
        "cli",
        "ide",
        "developer tool",
        "api",
        "debugger",
        "copilot",
        "compiler",
        "framework",
    ),
    "Open Source": (
        "open source",
        "open-source",
        "apache 2.0",
        "mit license",
        "github",
        "hugging face",
    ),
    "Data Engineering": (
        "postgresql",
        "pgvector",
        "data pipeline",
        "warehouse",
        "lakehouse",
        "etl",
        "sql",
        "kafka",
        "spark",
        "database",
    ),
    "Cloud": ("cloud", "kubernetes", "docker", "aws", "gcp", "azure", "serverless"),
    "Cybersecurity": (
        "security",
        "vulnerability",
        "cve",
        "zero-day",
        "encryption",
        "auth",
        "cybersecurity",
    ),
    "Research": (
        "arxiv",
        "paper",
        "benchmark",
        "research",
        "study",
        "crossref",
        "semantic scholar",
    ),
    "Technology Startups": (
        "startup",
        "seed round",
        "series a",
        "series b",
        "funding",
        "yc",
        "founder",
    ),
    "AI": ("ai", "artificial intelligence", "model", "reasoning"),
}

_KNOWN_ENTITIES: tuple[str, ...] = (
    "OpenAI",
    "Anthropic",
    "Google DeepMind",
    "Google Research",
    "Microsoft AI",
    "Meta AI",
    "NVIDIA",
    "GitHub",
    "Hugging Face",
    "arXiv",
    "Crossref",
    "Semantic Scholar",
    "Product Hunt",
    "Hacker News",
    "PostgreSQL",
    "Pgvector",
    "PyTorch",
    "TensorFlow",
    "Kubernetes",
    "Docker",
    "FastAPI",
    "Next.js",
    "React",
    "Python",
    "TypeScript",
    "LangChain",
    "Claude",
    "Gemini",
    "GPT",
    "Llama",
    "CUDA",
)

_SOURCE_IDENTITY_HOSTS: tuple[tuple[str, str, str], ...] = (
    ("openai.com", "openai", "official"),
    ("anthropic.com", "anthropic", "official"),
    ("deepmind.google", "google_deepmind", "official"),
    ("research.google", "google_research", "official"),
    ("microsoft.com", "microsoft_ai", "official"),
    ("ai.meta.com", "meta_ai", "official"),
    ("nvidia.com", "nvidia", "official"),
    ("github.com", "github", "verified"),
    ("huggingface.co", "huggingface", "verified"),
    ("arxiv.org", "arxiv", "verified"),
    ("crossref.org", "crossref", "verified"),
    ("semanticscholar.org", "semantic_scholar", "verified"),
    ("producthunt.com", "product_hunt", "verified"),
    ("ycombinator.com", "hacker_news", "verified"),
)


def infer_source_identity(endpoint_url: str, name: str = "") -> tuple[str, str]:
    """Infer a canonical source_identity and default verification_status from URL or name."""
    host = urllib.parse.urlsplit(endpoint_url.strip()).netloc.lower()
    lowered_name = name.lower()
    for domain, identity, verification in _SOURCE_IDENTITY_HOSTS:
        if domain in host or identity.replace("_", " ") in lowered_name:
            return identity, verification
    return "tech_news_rss", "unverified"


def classify_discovery(title: str, content_text: str) -> list[str]:
    """Classify a discovery into the FR-012 initial categories."""
    haystack = f"{clean_text(title)} {clean_text(content_text)}".lower()
    matched: list[str] = []
    for category in INITIAL_CATEGORIES:
        keywords = _CATEGORY_KEYWORDS.get(category, ())
        if any(kw in haystack for kw in keywords):
            matched.append(category)
    if not matched:
        matched.append("AI")
    return matched


def extract_entities(title: str, content_text: str) -> list[str]:
    """Extract known technology entities from title and content text."""
    haystack = f"{clean_text(title)} {clean_text(content_text)}"
    lowered = haystack.lower()
    found: list[str] = []
    for entity in _KNOWN_ENTITIES:
        if entity.lower() in lowered:
            found.append(entity)
    return found
