from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from app.core.config import Settings
from app.core.redis import ping_redis, redis_session
from app.core.s3 import S3ClientError, ping_s3, s3_session
from app.workers import (
    BaseJobTask,
    JobStatus,
    celery_app,
    compute_backoff_delay,
    generate_job_id,
    get_job_status,
)
from app.workers.base import clear_memory_job_store


def test_redis_session_configures_explicit_timeouts_and_closes() -> None:
    settings = Settings(
        environment="test",
        redis_url="redis://cache.internal:6379/1",
        redis_connect_timeout_seconds=1.5,
        redis_socket_timeout_seconds=3.5,
    )
    mock_client = MagicMock()
    mock_client.ping.return_value = True

    with patch("app.core.redis.redis.from_url", return_value=mock_client) as mock_from_url:
        with redis_session(settings) as client:
            assert client.ping() is True

    mock_from_url.assert_called_once_with(
        "redis://cache.internal:6379/1",
        socket_connect_timeout=1.5,
        socket_timeout=3.5,
        health_check_interval=30,
        decode_responses=True,
    )
    mock_client.close.assert_called_once()


def test_ping_redis_returns_false_on_error() -> None:
    settings = Settings(environment="test")
    with patch("app.core.redis.redis.from_url", side_effect=OSError("connection refused")):
        assert ping_redis(settings) is False


def test_s3_session_signs_requests_and_closes_on_exit() -> None:
    settings = Settings(
        environment="test",
        minio_endpoint="minio.internal:9000",
        minio_access_key="testkey",
        minio_secret_key="testsecret",
        minio_bucket="discoverx-test",
        s3_timeout_seconds=2.5,
    )

    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.read.return_value = b"hello-s3"
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = None

    with patch("app.core.s3.urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
        with s3_session(settings) as client:
            assert client.timeout == 2.5
            client.put_object("folder/item.txt", b"hello-s3", content_type="text/plain")
            data = client.get_object("folder/item.txt")
            assert data == b"hello-s3"

        with pytest.raises(S3ClientError, match="closed"):
            client.head_bucket()

    assert mock_urlopen.call_count == 2
    first_req = mock_urlopen.call_args_list[0].args[0]
    assert first_req.headers["Authorization"].startswith("AWS4-HMAC-SHA256 ")
    assert mock_urlopen.call_args_list[0].kwargs["timeout"] == 2.5


def test_ping_s3_checks_minio_health_with_timeout() -> None:
    settings = Settings(
        environment="test", minio_endpoint="minio.internal:9000", s3_timeout_seconds=1.25
    )
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = None

    with patch("app.core.s3.urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
        assert ping_s3(settings) is True

    mock_urlopen.assert_called_once_with(
        "http://minio.internal:9000/minio/health/live", timeout=1.25
    )


def test_celery_beat_and_job_base_configuration() -> None:
    assert "system-heartbeat-every-minute" in celery_app.conf.beat_schedule
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.timezone == "UTC"


def test_compute_backoff_delay_scales_exponentially() -> None:
    assert compute_backoff_delay(0, base_delay=2.0, max_delay=60.0, jitter=False) == 2.0
    assert compute_backoff_delay(1, base_delay=2.0, max_delay=60.0, jitter=False) == 4.0
    assert compute_backoff_delay(2, base_delay=2.0, max_delay=60.0, jitter=False) == 8.0
    assert compute_backoff_delay(10, base_delay=2.0, max_delay=60.0, jitter=False) == 60.0


def test_base_job_task_tracks_status_and_enforces_idempotency() -> None:
    clear_memory_job_store()

    class SampleTask(BaseJobTask):
        name = "tests.sample_task"

    task = SampleTask()
    job_id = generate_job_id()
    calls = 0

    def work(value: int) -> dict[str, int]:
        nonlocal calls
        calls += 1
        return {"doubled": value * 2}

    with patch("app.workers.base.redis_session", side_effect=OSError("no redis")):
        first = task.run_idempotent(work, 21, idempotency_key="idem-key-1", job_id=job_id)
        second = task.run_idempotent(work, 99, idempotency_key="idem-key-1")
        stored = get_job_status(job_id)

    assert calls == 1
    assert first["job_id"] == job_id
    assert first["status"] == str(JobStatus.SUCCEEDED)
    assert first["result"] == {"doubled": 42}
    assert second["job_id"] == job_id
    assert second["result"] == {"doubled": 42}
    assert stored is not None
    assert stored["status"] == str(JobStatus.SUCCEEDED)


def test_base_job_task_marks_retrying_and_releases_on_terminal_failure() -> None:
    clear_memory_job_store()

    class FailingTask(BaseJobTask):
        name = "tests.failing_task"
        max_retries = 0

    task = FailingTask()

    def boom() -> None:
        raise ValueError("downstream error")

    with patch("app.workers.base.redis_session", side_effect=OSError("no redis")):
        with pytest.raises(ValueError, match="downstream error"):
            task.run_idempotent(boom, idempotency_key="idem-fail-1", job_id="job-fail-1")

        stored = get_job_status("job-fail-1")
        assert stored is not None
        assert stored["status"] == str(JobStatus.FAILED)

        # Idempotency key was released on terminal failure, so a new attempt can run.
        recovered = task.run_idempotent(
            lambda: {"ok": True}, idempotency_key="idem-fail-1", job_id="job-recover-1"
        )
        assert recovered["status"] == str(JobStatus.SUCCEEDED)
