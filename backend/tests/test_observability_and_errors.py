from __future__ import annotations

import json
import logging
import uuid

from app.core.config import Settings
from app.core.errors import NotFoundError, reset_correlation_id, set_correlation_id
from app.core.logging import JsonLogFormatter
from app.main import create_app
from app.modules.identity.tenant import reset_current_workspace_id, set_current_workspace_id
from fastapi.testclient import TestClient


def test_correlation_id_propagation_and_structured_errors() -> None:
    app = create_app(Settings(environment="test"))

    @app.get("/test-app-error")
    def raise_app_error() -> None:
        raise NotFoundError("Item not found", details={"item_id": "123"})

    @app.get("/test-unhandled-error")
    def raise_unhandled_error() -> None:
        raise RuntimeError("boom")

    @app.get("/test-validation/{item_id}")
    def validate_item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    client = TestClient(app, raise_server_exceptions=False)

    # Propagates caller-provided correlation ID
    resp_ok = client.get("/health", headers={"X-Correlation-ID": "corr-abc-123"})
    assert resp_ok.status_code == 200
    assert resp_ok.headers["X-Correlation-ID"] == "corr-abc-123"

    # AppError returns structured envelope with matching correlation_id
    resp_not_found = client.get("/test-app-error", headers={"X-Correlation-ID": "corr-404"})
    assert resp_not_found.status_code == 404
    assert resp_not_found.headers["X-Correlation-ID"] == "corr-404"
    assert resp_not_found.json() == {
        "error": {
            "code": "RESOURCE_NOT_FOUND",
            "message": "Item not found",
            "correlation_id": "corr-404",
            "details": {"item_id": "123"},
        }
    }

    # Validation error returns 422 structured envelope
    resp_422 = client.get("/test-validation/not-an-int")
    assert resp_422.status_code == 422
    body_422 = resp_422.json()
    assert body_422["error"]["code"] == "VALIDATION_ERROR"
    assert body_422["error"]["correlation_id"] == resp_422.headers["X-Correlation-ID"]

    # Unhandled exception returns 500 without leaking internals
    resp_500 = client.get("/test-unhandled-error", headers={"X-Correlation-ID": "corr-500"})
    assert resp_500.status_code == 500
    assert resp_500.json() == {
        "error": {
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected internal error occurred",
            "correlation_id": "corr-500",
        }
    }


def test_json_log_formatter_includes_correlation_and_workspace() -> None:
    formatter = JsonLogFormatter()
    ws_id = uuid.uuid4()
    corr_token = set_correlation_id("corr-log-999")
    ws_token = set_current_workspace_id(ws_id)
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello %s",
            args=("world",),
            exc_info=None,
        )
        record.custom_field = "extra-val"
        formatted = json.loads(formatter.format(record))
    finally:
        reset_current_workspace_id(ws_token)
        reset_correlation_id(corr_token)

    assert formatted["level"] == "INFO"
    assert formatted["logger"] == "app.test"
    assert formatted["message"] == "hello world"
    assert formatted["correlation_id"] == "corr-log-999"
    assert formatted["workspace_id"] == str(ws_id)
    assert formatted["custom_field"] == "extra-val"


def test_prometheus_metrics_and_otel_trace_header() -> None:
    app = create_app(Settings(environment="test"))
    client = TestClient(app)

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    trace_id = health_resp.headers.get("X-Trace-ID")
    assert trace_id is not None and len(trace_id) == 32

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "http_requests_total" in metrics_resp.text
    assert "http_request_duration_seconds" in metrics_resp.text
    assert 'path="/health"' in metrics_resp.text
