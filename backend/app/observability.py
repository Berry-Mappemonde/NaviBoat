import json
import logging
from datetime import UTC, datetime
from logging.config import dictConfig
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI
from sqlalchemy import Engine
from starlette.types import Scope

from app.config import settings

logger = logging.getLogger("naviboat.http")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "event": record.getMessage(),
                **getattr(record, "request_fields", {}),
            },
            separators=(",", ":"),
        )


def configure_logging() -> None:
    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {"json": {"()": JsonFormatter}},
            "handlers": {"json": {"class": "logging.StreamHandler", "formatter": "json"}},
            "loggers": {
                "naviboat": {
                    "handlers": ["json"],
                    "level": settings.log_level,
                    "propagate": False,
                }
            },
        }
    )


def request_timer() -> tuple[str, float]:
    return uuid4().hex, perf_counter()


def request_log(scope: Scope, request_id: str, status: int, started: float) -> None:
    route = getattr(scope.get("route"), "path", None)
    if route and scope["path"].startswith("/api/") and not route.startswith("/api/"):
        # FastAPI versions with lazy routers expose the path before the app-level prefix.
        route = f"/api{route}"
    logger.log(
        logging.ERROR if status >= 500 else logging.INFO,
        "http.request",
        extra={
            "request_fields": {
                "request_id": request_id,
                "method": scope["method"],
                "route": route,
                "status": status,
                "duration_ms": round((perf_counter() - started) * 1_000, 2),
            }
        },
    )


def configure_tracing(app: FastAPI, engine: Engine) -> None:
    endpoint = settings.otel_exporter_otlp_endpoint
    if endpoint is None:
        return

    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.trace import Span
    from starlette.datastructures import URL

    def start_span(span: Span, scope: Scope) -> None:
        if scope["type"] == "http" and span.is_recording():
            scope["naviboat.server_span"] = span
            # Query strings are unnecessary for route-level traces.
            url = str(URL(scope=scope).replace(query=""))
            span.set_attribute("http.url", url)
            span.set_attribute("url.full", url)
            span.set_attribute("http.target", scope["path"])
            span.set_attribute("url.query", "")

    def correlate(span: Span, scope: Scope, message: dict) -> None:
        if message["type"] == "http.response.start":
            server_span = scope.pop("naviboat.server_span", None)
            request_id = scope.get("state", {}).get("request_id")
            if server_span is not None and request_id:
                server_span.set_attribute("naviboat.request_id", request_id)

    provider = TracerProvider(
        resource=Resource.create({"service.name": settings.otel_service_name})
    )
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=str(endpoint))))
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        server_request_hook=start_span,
        client_response_hook=correlate,
        exclude_spans=["receive"],
    )
    SQLAlchemyInstrumentor().instrument(engine=engine, tracer_provider=provider)
