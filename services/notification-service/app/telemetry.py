"""OpenTelemetry bootstrap (traces + metrics over OTLP/HTTP to the Collector).

Additive only: activated from app/__init__.py, and a no-op unless
OTEL_EXPORTER_OTLP_ENDPOINT is set, so unit tests and plain `uvicorn` runs behave as before.
FastAPI, httpx and SQLAlchemy are instrumented globally, which gives W3C `traceparent`
propagation across HTTP calls and a span for every MySQL statement.
"""
import logging
import os

log = logging.getLogger("telemetry")


def setup(service_name: str) -> None:
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return
    try:
        from opentelemetry import metrics, trace
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({
            "service.name": os.getenv("OTEL_SERVICE_NAME", service_name),
            "service.namespace": "mumbai-local",
            "deployment.environment": os.getenv("DEPLOYMENT_ENV", "local"),
        })
        tracer_provider = TracerProvider(resource=resource)
        tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(tracer_provider)

        reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=10_000)
        metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))

        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        FastAPIInstrumentor().instrument()      # patches FastAPI, so apps created later are traced
        HTTPXClientInstrumentor().instrument()  # injects `traceparent` on outgoing calls
        try:  # the mock gateway has no database
            from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
            SQLAlchemyInstrumentor().instrument()
        except ImportError:
            pass
        log.info("OpenTelemetry enabled for %s -> %s", service_name, endpoint)
    except Exception:  # telemetry must never stop the service from starting
        log.exception("OpenTelemetry setup failed; continuing without it")
