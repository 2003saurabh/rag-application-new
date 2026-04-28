"""Structured JSON logging and correlation ID middleware."""

import logging
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

# Context variable holding the current request's correlation ID
correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="")


def get_correlation_id() -> str:
    """Return the correlation ID for the current context."""
    return correlation_id_ctx.get()


class JSONFormatter(logging.Formatter):
    """Formats log records as single-line JSON with required fields."""

    def format(self, record: logging.LogRecord) -> str:
        import json

        entry: dict = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "operation": getattr(record, "operation", record.name),
            "correlation_id": get_correlation_id(),
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry)


def setup_logging(log_level: str = "INFO") -> None:
    """Configure the root logger with structured JSON output."""
    root = logging.getLogger()
    root.setLevel(log_level.upper())

    # Avoid duplicate handlers on repeated calls
    if not any(isinstance(h, logging.StreamHandler) and isinstance(h.formatter, JSONFormatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JSONFormatter())
        root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a logger bound to *name*."""
    return logging.getLogger(name)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Generates a UUID correlation ID per request and attaches it to the log context."""

    async def dispatch(self, request: Request, call_next) -> Response:
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = correlation_id_ctx.set(cid)
        try:
            response: Response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            return response
        finally:
            correlation_id_ctx.reset(token)
