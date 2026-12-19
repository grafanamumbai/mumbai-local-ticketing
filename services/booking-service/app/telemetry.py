"""OpenTelemetry bootstrap (traces + metrics over OTLP/HTTP to the Collector).

Additive only: activated from app/__init__.py, and a no-op unless
OTEL_EXPORTER_OTLP_ENDPOINT is set, so unit tests and plain `uvicorn` runs behave as before.
FastAPI, httpx and SQLAlchemy are instrumented globally, which gives W3C `traceparent`
propagation across HTTP calls and a span for every MySQL statement.
"""
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from contextlib import nullcontext

log = logging.getLogger("telemetry")
_SERVICE = "unknown"


def setup(service_name: str) -> None:
    global _SERVICE
    _SERVICE = service_name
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


# --------------------------------------------------------------------------- PII masking
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _mask_email(m: "re.Match") -> str:
    local, _, domain = m.group(0).partition("@")
    return f"{local[:1]}***@{domain}"


def mask_pii(text):
    """Mask e-mail addresses (d***@example.com). Non-strings are returned unchanged."""
    return _EMAIL.sub(_mask_email, text) if isinstance(text, str) else text


# ------------------------------------------------------------------ span helpers
# All helpers are best effort: a telemetry problem must never affect a booking.
def annotate(attrs: dict) -> None:
    """Set attributes on the current span (strings are PII-masked)."""
    try:
        from opentelemetry import trace
        span = trace.get_current_span()
        if span.is_recording():
            for key, value in attrs.items():
                if value is not None:
                    span.set_attribute(key, mask_pii(value))
    except Exception:
        pass


def add_event(name: str, attrs: dict | None = None) -> None:
    try:
        from opentelemetry import trace
        span = trace.get_current_span()
        if span.is_recording():
            span.add_event(name, {k: mask_pii(v) for k, v in (attrs or {}).items() if v is not None})
    except Exception:
        pass


# Remembers the trace that created each hold/booking, so later work with no parent request
# (the expiry job, a REFUND_REQUIRED limbo event) can point back at it with a span link.
# In memory and bounded: after a restart the link is skipped and `booking.id` still finds the trail.
_HOLDS: "OrderedDict[str, tuple]" = OrderedDict()
_HOLDS_LOCK = threading.Lock()
_HOLDS_MAX = 5000
_HOLDS_TTL_SECONDS = 1800


def remember(booking_id: str) -> None:
    try:
        from opentelemetry import trace
        ctx = trace.get_current_span().get_span_context()
        if not ctx.is_valid:
            return
        now = time.monotonic()
        with _HOLDS_LOCK:
            _HOLDS[booking_id] = (ctx, now)
            _HOLDS.move_to_end(booking_id)
            while len(_HOLDS) > _HOLDS_MAX or (_HOLDS and now - next(iter(_HOLDS.values()))[1] > _HOLDS_TTL_SECONDS):
                _HOLDS.popitem(last=False)
    except Exception:
        pass


def _links_for(booking_ids, reason: str) -> list:
    from opentelemetry.trace import Link
    links = []
    with _HOLDS_LOCK:
        for bid in booking_ids[:50]:
            item = _HOLDS.get(bid)
            if item:
                links.append(Link(item[0], {"link.reason": reason, "booking.id": bid}))
    return links


def expiry_span(booking_ids: list):
    """Span around one expiry sweep that released holds; linked to each booking's creating trace."""
    if not booking_ids:
        return nullcontext()
    try:
        from opentelemetry import trace
        return trace.get_tracer("mumbai-local").start_as_current_span(
            "expiry_job.release_expired_holds",
            links=_links_for(booking_ids, "hold created by this booking"),
            attributes={"expired.count": len(booking_ids),
                        "booking.ids": ",".join(booking_ids[:20])},
            record_exception=False, set_status_on_exception=False)
    except Exception:
        return nullcontext()


def record_refund_required(booking_id: str, payment_id, amount_inr, reason: str, event_id=None) -> None:
    """Paid but the seats were already released: an ERROR span + event tied to the booking."""
    try:
        from opentelemetry import trace
        from opentelemetry.trace import Status, StatusCode
        attrs = {"booking.id": booking_id, "payment.id": payment_id or "unknown",
                 "refund.required": True, "refund.amount_inr": float(amount_inr or 0),
                 "refund.reason": reason}
        with trace.get_tracer("mumbai-local").start_as_current_span(
                "REFUND_REQUIRED", links=_links_for([booking_id], "booking whose hold expired mid-payment"),
                attributes=attrs, record_exception=False, set_status_on_exception=False) as span:
            span.set_status(Status(StatusCode.ERROR, "paid but seats released; refund required"))
            span.add_event("REFUND_REQUIRED", attrs)
        annotate({"refund.required": True, "booking.id": booking_id})
        corridor = {"route_corridor": corridor_of(event_id)}
        count("refund_required", corridor, description="Paid but seats released (money in limbo)")
        count("refund_required_inr", corridor, value=float(amount_inr or 0),
              description="Rupees paid but not ticketed, awaiting refund")
    except Exception:
        pass


# ------------------------------------------------------------------ business metrics
# Labels are an ALLOWLIST with bounded values, so a booking id, seat number, e-mail or
# idempotency key can never become a Prometheus label, whatever a caller passes in.
_CORRIDORS = {1: "western", 2: "central", 3: "harbour"}
_ALLOWED_LABELS = ("route_corridor", "status", "error_code", "outcome")
_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,47}$")
_INSTRUMENTS: dict = {}
_INSTRUMENTS_LOCK = threading.Lock()


def corridor_of(event_id) -> str:
    """Event id -> Mumbai Local line (bounded: western | central | harbour | other)."""
    try:
        return _CORRIDORS.get(int(event_id), "other")
    except (TypeError, ValueError):
        return "other"


def _labels(attrs: dict | None) -> dict:
    out = {"service": _SERVICE}
    for key in _ALLOWED_LABELS:
        value = (attrs or {}).get(key)
        if value is None:
            continue
        value = str(value)
        if key == "error_code" and not _CODE.match(value):
            value = "OTHER"
        out[key] = value[:32]
    return out


def count(name: str, attrs: dict | None = None, value: float = 1, description: str = "") -> None:
    """Increment a counter (exported as <name>_total). Never raises."""
    try:
        from opentelemetry import metrics
        with _INSTRUMENTS_LOCK:
            counter = _INSTRUMENTS.get(name)
            if counter is None:
                counter = metrics.get_meter("mumbai-local").create_counter(name, description=description)
                _INSTRUMENTS[name] = counter
        counter.add(value, _labels(attrs))
    except Exception:
        pass


def gauge(name: str, read, description: str = "") -> None:
    """Register an observable gauge once. read() -> [(attrs, value), ...], called every export."""
    try:
        from opentelemetry import metrics
        from opentelemetry.metrics import Observation
        with _INSTRUMENTS_LOCK:
            if name in _INSTRUMENTS:
                return

            def _callback(options):
                try:
                    from opentelemetry.instrumentation.utils import suppress_instrumentation
                    with suppress_instrumentation():   # no span for the gauge's own DB query
                        rows = read()
                    return [Observation(v, _labels(a)) for a, v in rows]
                except Exception:
                    return []

            _INSTRUMENTS[name] = metrics.get_meter("mumbai-local").create_observable_gauge(
                name, callbacks=[_callback], description=description)
    except Exception:
        pass
