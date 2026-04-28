"""Unit tests for structured logging and correlation ID middleware."""

import json
import logging
import uuid

import pytest
from starlette.testclient import TestClient

from app.core.logging import (
    CorrelationIdMiddleware,
    JSONFormatter,
    correlation_id_ctx,
    get_correlation_id,
    get_logger,
    setup_logging,
)
from app.main import app


client = TestClient(app)


class TestJSONFormatter:
    """Tests for the JSONFormatter."""

    def test_format_contains_required_fields(self):
        formatter = JSONFormatter()
        record = logging.LogRecord(
            name="test.op",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="hello",
            args=None,
            exc_info=None,
        )
        output = formatter.format(record)
        entry = json.loads(output)
        assert "timestamp" in entry
        assert entry["level"] == "INFO"
        assert entry["message"] == "hello"
        assert "correlation_id" in entry
        assert "operation" in entry

    def test_format_uses_custom_operation(self):
        formatter = JSONFormatter()
        record = logging.LogRecord(
            name="test",
            level=logging.WARNING,
            pathname="",
            lineno=0,
            msg="warn",
            args=None,
            exc_info=None,
        )
        record.operation = "document_ingest"  # type: ignore[attr-defined]
        entry = json.loads(formatter.format(record))
        assert entry["operation"] == "document_ingest"

    def test_format_defaults_operation_to_logger_name(self):
        formatter = JSONFormatter()
        record = logging.LogRecord(
            name="my.logger",
            level=logging.DEBUG,
            pathname="",
            lineno=0,
            msg="debug",
            args=None,
            exc_info=None,
        )
        entry = json.loads(formatter.format(record))
        assert entry["operation"] == "my.logger"

    def test_format_includes_exception(self):
        formatter = JSONFormatter()
        try:
            raise ValueError("boom")
        except ValueError:
            import sys
            record = logging.LogRecord(
                name="test",
                level=logging.ERROR,
                pathname="",
                lineno=0,
                msg="error",
                args=None,
                exc_info=sys.exc_info(),
            )
        entry = json.loads(formatter.format(record))
        assert "exception" in entry
        assert "ValueError" in entry["exception"]


class TestCorrelationId:
    """Tests for correlation ID context variable helpers."""

    def test_default_is_empty_string(self):
        # In a fresh context the default should be empty
        token = correlation_id_ctx.set("")
        try:
            assert get_correlation_id() == ""
        finally:
            correlation_id_ctx.reset(token)

    def test_set_and_get(self):
        cid = str(uuid.uuid4())
        token = correlation_id_ctx.set(cid)
        try:
            assert get_correlation_id() == cid
        finally:
            correlation_id_ctx.reset(token)


class TestCorrelationIdMiddleware:
    """Tests for the CorrelationIdMiddleware via the FastAPI test client."""

    def test_generates_correlation_id_when_absent(self):
        resp = client.get("/health")
        assert resp.status_code == 200
        cid = resp.headers.get("X-Correlation-ID")
        assert cid is not None
        # Should be a valid UUID
        uuid.UUID(cid)

    def test_echoes_provided_correlation_id(self):
        custom_cid = str(uuid.uuid4())
        resp = client.get("/health", headers={"X-Correlation-ID": custom_cid})
        assert resp.headers["X-Correlation-ID"] == custom_cid


class TestSetupLogging:
    """Tests for setup_logging helper."""

    def test_sets_root_log_level(self):
        setup_logging("DEBUG")
        assert logging.getLogger().level == logging.DEBUG
        # Reset
        setup_logging("INFO")

    def test_get_logger_returns_logger(self):
        logger = get_logger("test.module")
        assert isinstance(logger, logging.Logger)
        assert logger.name == "test.module"
