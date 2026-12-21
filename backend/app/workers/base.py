from __future__ import annotations

import json
import random
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from celery import Task

from app.core.logging import get_logger
from app.core.redis import redis_session

logger = get_logger(__name__)

_JOB_KEY_PREFIX = "discoverx:job:"
_IDEMPOTENCY_KEY_PREFIX = "discoverx:idempotency:"
_DEFAULT_JOB_TTL_SECONDS = 86400

_memory_lock = threading.Lock()
_memory_jobs: dict[str, dict[str, Any]] = {}
_memory_idempotency: dict[str, str] = {}


class JobStatus(StrEnum):
    """Lifecycle states for background jobs."""

    PENDING = "pending"
    RUNNING = "running"
    RETRYING = "retrying"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class JobRecord:
    """Structured metadata and status for a background job execution."""

    job_id: str
    task_name: str
    status: JobStatus = JobStatus.PENDING
    idempotency_key: str | None = None
    attempts: int = 0
    result: Any = None
    error: str | None = None
    updated_at: str = field(default_factory=lambda: datetime.now(tz=UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["status"] = str(self.status)
        return payload


def generate_job_id() -> str:
    """Generate a unique job identifier."""
    return uuid.uuid4().hex


def compute_backoff_delay(
    attempt: int,
    *,
    base_delay: float = 2.0,
    max_delay: float = 300.0,
    jitter: bool = True,
) -> float:
    """Compute exponential backoff delay in seconds with optional full jitter."""
    exponent = max(0, attempt)
    raw = min(max_delay, base_delay * (2**exponent))
    if not jitter:
        return float(raw)
    return round(random.uniform(raw * 0.5, raw), 3)  # noqa: S311


def save_job_record(record: JobRecord, *, ttl_seconds: int = _DEFAULT_JOB_TTL_SECONDS) -> None:
    """Persist a job status record to Redis, falling back to in-memory storage if unavailable."""
    record.updated_at = datetime.now(tz=UTC).isoformat()
    payload = record.to_dict()
    try:
        with redis_session() as client:
            client.setex(f"{_JOB_KEY_PREFIX}{record.job_id}", ttl_seconds, json.dumps(payload))
            return
    except Exception:
        pass
    with _memory_lock:
        _memory_jobs[record.job_id] = payload


def get_job_status(job_id: str) -> dict[str, Any] | None:
    """Fetch a job status record by job_id from Redis or in-memory fallback."""
    try:
        with redis_session() as client:
            raw = client.get(f"{_JOB_KEY_PREFIX}{job_id}")
            if raw is not None:
                return json.loads(raw)
    except Exception:
        pass
    with _memory_lock:
        return _memory_jobs.get(job_id)


def claim_idempotency_key(
    idempotency_key: str,
    job_id: str,
    *,
    ttl_seconds: int = _DEFAULT_JOB_TTL_SECONDS,
) -> tuple[bool, str]:
    """Claim an idempotency key for job_id.

    Returns (claimed, owner_job_id). If claimed is False, owner_job_id is the existing job_id.
    """
    redis_key = f"{_IDEMPOTENCY_KEY_PREFIX}{idempotency_key}"
    try:
        with redis_session() as client:
            was_set = client.set(redis_key, job_id, nx=True, ex=ttl_seconds)
            if was_set:
                return True, job_id
            existing = client.get(redis_key)
            return False, str(existing or job_id)
    except Exception:
        pass

    with _memory_lock:
        existing = _memory_idempotency.get(idempotency_key)
        if existing is None:
            _memory_idempotency[idempotency_key] = job_id
            return True, job_id
        return False, existing


def release_idempotency_key(idempotency_key: str) -> None:
    """Release an idempotency key (e.g. after terminal failure so callers may retry)."""
    try:
        with redis_session() as client:
            client.delete(f"{_IDEMPOTENCY_KEY_PREFIX}{idempotency_key}")
            return
    except Exception:
        pass
    with _memory_lock:
        _memory_idempotency.pop(idempotency_key, None)


def clear_memory_job_store() -> None:
    """Clear the in-memory fallback stores (intended for unit tests)."""
    with _memory_lock:
        _memory_jobs.clear()
        _memory_idempotency.clear()


class BaseJobTask(Task):
    """Celery Task base with unique job IDs, status tracking, retries, and idempotency."""

    abstract = True
    autoretry_for = (Exception,)
    max_retries = 3
    default_retry_delay = 2
    retry_backoff = True
    retry_backoff_max = 300
    retry_jitter = True

    def resolve_job_id(self) -> str:
        req_id = getattr(getattr(self, "request", None), "id", None)
        return str(req_id) if req_id else generate_job_id()

    def run_idempotent(
        self,
        fn: Any,
        *args: Any,
        idempotency_key: str | None = None,
        job_id: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute a job callable with status tracking and optional idempotency deduplication."""
        resolved_id = job_id or self.resolve_job_id()
        if idempotency_key:
            claimed, owner_id = claim_idempotency_key(idempotency_key, resolved_id)
            if not claimed:
                existing = get_job_status(owner_id)
                logger.info(
                    "job_deduplicated",
                    extra={
                        "job_id": owner_id,
                        "task_name": self.name,
                        "idempotency_key": idempotency_key,
                    },
                )
                return existing or {
                    "job_id": owner_id,
                    "task_name": self.name,
                    "status": str(JobStatus.SKIPPED),
                    "idempotency_key": idempotency_key,
                    "deduplicated": True,
                }

        attempts = getattr(getattr(self, "request", None), "retries", 0) + 1
        record = JobRecord(
            job_id=resolved_id,
            task_name=self.name or "unknown",
            status=JobStatus.RUNNING,
            idempotency_key=idempotency_key,
            attempts=attempts,
        )
        save_job_record(record)
        try:
            result = fn(*args, **kwargs)
            record.status = JobStatus.SUCCEEDED
            record.result = result
            save_job_record(record)
            return record.to_dict()
        except Exception as exc:
            record.error = str(exc)
            will_retry = attempts <= self.max_retries
            record.status = JobStatus.RETRYING if will_retry else JobStatus.FAILED
            save_job_record(record)
            if not will_retry and idempotency_key:
                release_idempotency_key(idempotency_key)
            raise

    def on_retry(self, exc: Exception, task_id: str, args: Any, kwargs: Any, einfo: Any) -> None:
        retries = getattr(getattr(self, "request", None), "retries", 0)
        save_job_record(
            JobRecord(
                job_id=task_id,
                task_name=self.name or "unknown",
                status=JobStatus.RETRYING,
                idempotency_key=kwargs.get("idempotency_key") if isinstance(kwargs, dict) else None,
                attempts=retries + 1,
                error=str(exc),
            )
        )
        super().on_retry(exc, task_id, args, kwargs, einfo)

    def on_failure(self, exc: Exception, task_id: str, args: Any, kwargs: Any, einfo: Any) -> None:
        retries = getattr(getattr(self, "request", None), "retries", 0)
        save_job_record(
            JobRecord(
                job_id=task_id,
                task_name=self.name or "unknown",
                status=JobStatus.FAILED,
                idempotency_key=kwargs.get("idempotency_key") if isinstance(kwargs, dict) else None,
                attempts=retries + 1,
                error=str(exc),
            )
        )
        super().on_failure(exc, task_id, args, kwargs, einfo)
