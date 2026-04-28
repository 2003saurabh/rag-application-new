"""S3 connector for downloading PDF documents."""

import logging
import re
import tempfile
from pathlib import Path

from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

MAX_PDF_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB

# Pattern to detect AWS access key IDs and secret keys in error messages
_AWS_KEY_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"[A-Za-z0-9/+=]{40}"),
]


def _sanitize_error_message(message: str) -> str:
    """Remove any AWS credential patterns from an error message."""
    sanitized = message
    for pattern in _AWS_KEY_PATTERNS:
        sanitized = pattern.sub("[REDACTED]", sanitized)
    return sanitized


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------


class S3NotFoundError(Exception):
    """Raised when the requested S3 object does not exist."""

    def __init__(self, bucket: str, key: str):
        self.bucket = bucket
        self.key = key
        super().__init__(f"Object not found: s3://{bucket}/{key}")


class S3AccessError(Exception):
    """Raised on permission / credential errors (message is sanitized)."""

    def __init__(self, message: str = "Access denied to the requested S3 resource"):
        super().__init__(_sanitize_error_message(message))


class S3FileTooLargeError(Exception):
    """Raised when the S3 object exceeds the 50 MB size limit."""

    def __init__(self, size_bytes: int):
        self.size_bytes = size_bytes
        super().__init__(
            f"File size {size_bytes} bytes exceeds the 50 MB limit"
        )


# ---------------------------------------------------------------------------
# S3Connector
# ---------------------------------------------------------------------------


class S3Connector:
    """Downloads PDF files from AWS S3 with validation and error handling."""

    def __init__(self, s3_client):
        self._client = s3_client

    def download_pdf(self, bucket: str, key: str) -> Path:
        """Download a PDF from S3 to a local temp file.

        Validates that the object exists and its size is within the 50 MB
        limit before downloading.

        Returns the ``Path`` to the downloaded temporary file.

        Raises:
            S3NotFoundError: object does not exist (maps to 404).
            S3FileTooLargeError: object exceeds 50 MB (maps to 413).
            S3AccessError: permission / credential error (maps to 502,
                           message is sanitized to prevent credential leakage).
        """
        try:
            head = self._client.head_object(Bucket=bucket, Key=key)
        except ClientError as exc:
            self._handle_client_error(exc, bucket, key)

        content_length = head.get("ContentLength", 0)
        if content_length > MAX_PDF_SIZE_BYTES:
            raise S3FileTooLargeError(content_length)

        try:
            tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
            self._client.download_fileobj(bucket, key, tmp)
            tmp.close()
            return Path(tmp.name)
        except ClientError as exc:
            self._handle_client_error(exc, bucket, key)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _handle_client_error(exc: ClientError, bucket: str, key: str):
        """Translate boto3 ClientError into domain exceptions."""
        code = exc.response.get("Error", {}).get("Code", "")

        if code in ("404", "NoSuchKey"):
            raise S3NotFoundError(bucket, key) from exc

        if code in ("403", "AccessDenied"):
            raise S3AccessError(
                "Access denied to the requested S3 resource"
            ) from exc

        # Any other error → generic upstream error with sanitized message
        raw_message = str(exc)
        raise S3AccessError(
            _sanitize_error_message(
                f"S3 operation failed: {raw_message}"
            )
        ) from exc
