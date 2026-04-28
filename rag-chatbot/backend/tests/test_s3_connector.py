"""Unit tests for S3Connector."""

import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from app.services.s3_connector import (
    MAX_PDF_SIZE_BYTES,
    S3AccessError,
    S3Connector,
    S3FileTooLargeError,
    S3NotFoundError,
    _sanitize_error_message,
)

BUCKET = "test-bucket"
KEY = "docs/report.pdf"


def _make_client_error(code: str, message: str = "error") -> ClientError:
    return ClientError(
        {"Error": {"Code": code, "Message": message}},
        "HeadObject",
    )


def _mock_s3_client(content_length: int = 1024, download_data: bytes = b"%PDF-1.4 test"):
    """Return a mock boto3 S3 client with head_object and download_fileobj."""
    client = MagicMock()
    client.head_object.return_value = {"ContentLength": content_length}

    def _download(bucket, key, fileobj):
        fileobj.write(download_data)

    client.download_fileobj.side_effect = _download
    return client


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


class TestDownloadPdfHappyPath:
    def test_returns_path_to_temp_file(self):
        client = _mock_s3_client(content_length=2048, download_data=b"%PDF-data")
        connector = S3Connector(client)

        result = connector.download_pdf(BUCKET, KEY)

        assert isinstance(result, Path)
        assert result.exists()
        assert result.suffix == ".pdf"
        # Verify content was written
        assert result.read_bytes() == b"%PDF-data"
        # Cleanup
        result.unlink()

    def test_calls_head_object_with_correct_params(self):
        client = _mock_s3_client()
        connector = S3Connector(client)

        connector.download_pdf(BUCKET, KEY)

        client.head_object.assert_called_once_with(Bucket=BUCKET, Key=KEY)

    def test_calls_download_fileobj_with_correct_bucket_and_key(self):
        client = _mock_s3_client()
        connector = S3Connector(client)

        result = connector.download_pdf(BUCKET, KEY)

        args = client.download_fileobj.call_args
        assert args[0][0] == BUCKET
        assert args[0][1] == KEY
        result.unlink()

    def test_exactly_50mb_is_allowed(self):
        client = _mock_s3_client(content_length=MAX_PDF_SIZE_BYTES)
        connector = S3Connector(client)

        result = connector.download_pdf(BUCKET, KEY)

        assert isinstance(result, Path)
        result.unlink()


# ---------------------------------------------------------------------------
# Size limit
# ---------------------------------------------------------------------------


class TestFileSizeLimit:
    def test_exceeds_50mb_raises_too_large(self):
        client = _mock_s3_client(content_length=MAX_PDF_SIZE_BYTES + 1)
        connector = S3Connector(client)

        with pytest.raises(S3FileTooLargeError) as exc_info:
            connector.download_pdf(BUCKET, KEY)

        assert exc_info.value.size_bytes == MAX_PDF_SIZE_BYTES + 1
        assert "50 MB" in str(exc_info.value)

    def test_too_large_does_not_download(self):
        client = _mock_s3_client(content_length=MAX_PDF_SIZE_BYTES + 100)
        connector = S3Connector(client)

        with pytest.raises(S3FileTooLargeError):
            connector.download_pdf(BUCKET, KEY)

        client.download_fileobj.assert_not_called()


# ---------------------------------------------------------------------------
# Not found
# ---------------------------------------------------------------------------


class TestNotFound:
    @pytest.mark.parametrize("code", ["404", "NoSuchKey"])
    def test_head_object_not_found_raises(self, code):
        client = MagicMock()
        client.head_object.side_effect = _make_client_error(code)
        connector = S3Connector(client)

        with pytest.raises(S3NotFoundError) as exc_info:
            connector.download_pdf(BUCKET, KEY)

        assert exc_info.value.bucket == BUCKET
        assert exc_info.value.key == KEY

    @pytest.mark.parametrize("code", ["404", "NoSuchKey"])
    def test_download_not_found_raises(self, code):
        client = _mock_s3_client()
        client.download_fileobj.side_effect = _make_client_error(code)
        connector = S3Connector(client)

        with pytest.raises(S3NotFoundError):
            connector.download_pdf(BUCKET, KEY)


# ---------------------------------------------------------------------------
# Access denied
# ---------------------------------------------------------------------------


class TestAccessDenied:
    @pytest.mark.parametrize("code", ["403", "AccessDenied"])
    def test_head_object_access_denied_raises(self, code):
        client = MagicMock()
        client.head_object.side_effect = _make_client_error(code)
        connector = S3Connector(client)

        with pytest.raises(S3AccessError):
            connector.download_pdf(BUCKET, KEY)

    @pytest.mark.parametrize("code", ["403", "AccessDenied"])
    def test_download_access_denied_raises(self, code):
        client = _mock_s3_client()
        client.download_fileobj.side_effect = _make_client_error(code)
        connector = S3Connector(client)

        with pytest.raises(S3AccessError):
            connector.download_pdf(BUCKET, KEY)

    def test_access_denied_message_is_generic(self):
        client = MagicMock()
        client.head_object.side_effect = _make_client_error(
            "AccessDenied",
            "User: arn:aws:iam::123:user/x with key AKIAIOSFODNN7EXAMPLE is not authorized",
        )
        connector = S3Connector(client)

        with pytest.raises(S3AccessError) as exc_info:
            connector.download_pdf(BUCKET, KEY)

        msg = str(exc_info.value)
        assert "AKIA" not in msg
        assert "secret" not in msg.lower() or "REDACTED" in msg


# ---------------------------------------------------------------------------
# Other / unexpected errors → S3AccessError (502)
# ---------------------------------------------------------------------------


class TestOtherErrors:
    def test_unknown_error_code_raises_access_error(self):
        client = MagicMock()
        client.head_object.side_effect = _make_client_error(
            "InternalError", "Something went wrong"
        )
        connector = S3Connector(client)

        with pytest.raises(S3AccessError):
            connector.download_pdf(BUCKET, KEY)

    def test_error_message_with_aws_key_is_sanitized(self):
        client = MagicMock()
        client.head_object.side_effect = _make_client_error(
            "InternalError",
            "Failed for AKIAIOSFODNN7EXAMPLE with secret wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        )
        connector = S3Connector(client)

        with pytest.raises(S3AccessError) as exc_info:
            connector.download_pdf(BUCKET, KEY)

        msg = str(exc_info.value)
        assert "AKIAIOSFODNN7EXAMPLE" not in msg


# ---------------------------------------------------------------------------
# Sanitize helper
# ---------------------------------------------------------------------------


class TestSanitizeErrorMessage:
    def test_removes_akia_pattern(self):
        raw = "Error for AKIAIOSFODNN7EXAMPLE in bucket"
        assert "AKIA" not in _sanitize_error_message(raw)

    def test_leaves_clean_message_unchanged(self):
        raw = "Connection timed out"
        assert _sanitize_error_message(raw) == raw

    def test_removes_secret_key_pattern(self):
        raw = "key=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
        result = _sanitize_error_message(raw)
        assert "wJalrXUtnFEMI" not in result
