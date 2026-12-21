from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Response
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response as StarletteResponse

from app.core.config import Settings
from app.core.errors import get_correlation_id

TRACE_ID_HEADER = "X-Trace-ID"


@dataclass
class TelemetryState:
    """Container for Prometheus registry, metrics, and OpenTelemetry tracer."""

    registry: CollectorRegistry
    requests_total: Counter
    request_duration_seconds: Histogram
    requests_in_progress: Gauge
    tracer_provider: TracerProvider
    tracer: trace.Tracer


def _build_telemetry_state(settings: Settings) -> TelemetryState:
    registry = CollectorRegistry(auto_describe=True)
    requests_total = Counter(
        "http_requests_total",
        "Total HTTP requests processed by the API",
        labelnames=("method", "path", "status_code"),
        registry=registry,
    )
    request_duration_seconds = Histogram(
        "http_request_duration_seconds",
        "HTTP request latency in seconds",
        labelnames=("method", "path"),
        registry=registry,
    )
    requests_in_progress = Gauge(
        "http_requests_in_progress",
        "Number of HTTP requests currently in progress",
        labelnames=("method", "path"),
        registry=registry,
    )

    resource = Resource.create(
        {
            "service.name": settings.app_name,
            "deployment.environment": settings.environment,
        }
    )
    tracer_provider = TracerProvider(resource=resource)
    tracer = tracer_provider.get_tracer("discoverx.api")

    return TelemetryState(
        registry=registry,
        requests_total=requests_total,
        request_duration_seconds=request_duration_seconds,
        requests_in_progress=requests_in_progress,
        tracer_provider=tracer_provider,
        tracer=tracer,
    )


def _resolve_route_path(request: Request) -> str:
    route = request.scope.get("route")
    route_path = getattr(route, "path", None)
    return route_path if isinstance(route_path, str) else request.url.path


class TelemetryMiddleware(BaseHTTPMiddleware):
    """Record Prometheus HTTP metrics and OpenTelemetry spans per request."""

    def __init__(self, app: Any, telemetry: TelemetryState, otel_enabled: bool = True) -> None:
        super().__init__(app)
        self._telemetry = telemetry
        self._otel_enabled = otel_enabled

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> StarletteResponse:
        method = request.method
        raw_path = request.url.path
        start = time.perf_counter()
        status_code = 500
        trace_id_hex: str | None = None

        self._telemetry.requests_in_progress.labels(method=method, path=raw_path).inc()
        try:
            if self._otel_enabled:
                with self._telemetry.tracer.start_as_current_span(f"{method} {raw_path}") as span:
                    span_ctx = span.get_span_context()
                    if span_ctx.is_valid:
                        trace_id_hex = format(span_ctx.trace_id, "032x")
                    span.set_attribute("http.method", method)
                    span.set_attribute("http.target", raw_path)
                    correlation_id = (
                        getattr(request.state, "correlation_id", None) or get_correlation_id()
                    )
                    if correlation_id:
                        span.set_attribute("correlation.id", correlation_id)

                    response = await call_next(request)
                    status_code = response.status_code
                    span.set_attribute("http.route", _resolve_route_path(request))
                    span.set_attribute("http.status_code", status_code)
            else:
                response = await call_next(request)
                status_code = response.status_code
        finally:
            duration = time.perf_counter() - start
            route_path = _resolve_route_path(request)
            self._telemetry.requests_in_progress.labels(method=method, path=raw_path).dec()
            self._telemetry.request_duration_seconds.labels(method=method, path=route_path).observe(
                duration
            )
            self._telemetry.requests_total.labels(
                method=method, path=route_path, status_code=str(status_code)
            ).inc()

        if trace_id_hex:
            response.headers[TRACE_ID_HEADER] = trace_id_hex
        return response


def configure_telemetry(app: FastAPI, settings: Settings) -> TelemetryState:
    """Wire Prometheus /metrics endpoint and OpenTelemetry request tracing onto FastAPI."""
    telemetry = _build_telemetry_state(settings)
    app.state.telemetry = telemetry

    app.add_middleware(
        TelemetryMiddleware,
        telemetry=telemetry,
        otel_enabled=settings.otel_enabled,
    )

    @app.get("/metrics", include_in_schema=False, tags=["system"])
    def metrics() -> Response:
        return Response(
            content=generate_latest(telemetry.registry),
            media_type=CONTENT_TYPE_LATEST,
        )

    return telemetry
