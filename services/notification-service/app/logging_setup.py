"""JSON logs to the console, with the correlation id on every line."""
import logging
import sys
from contextvars import ContextVar
from pythonjsonlogger import jsonlogger

from . import telemetry

correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="-")


class _CorrelationFilter(logging.Filter):
    def filter(self, record):
        record.correlationId = correlation_id_var.get()
        return True


class _RedactingFormatter(jsonlogger.JsonFormatter):
    """Same JSON lines as before, with any e-mail address masked (PII never reaches Loki)."""

    def format(self, record):
        return telemetry.mask_pii(super().format(record))


def setup_logging(service_name: str) -> logging.Logger:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        _RedactingFormatter("%(asctime)s %(levelname)s %(name)s %(correlationId)s %(message)s")
    )
    handler.addFilter(_CorrelationFilter())
    logger = logging.getLogger(service_name)
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    telemetry.attach_logs(logger)   # also ship to Loki over OTLP
    return logger
