"""Unit tests for admin document management endpoints."""

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.schemas import DocumentChunk, ChunkMetadata
from app.services.auth import TokenClaims
from app.services.exceptions import DocumentProcessingError
from app.services.s3_connector import S3AccessError, S3FileTooLargeError, S3NotFoundError

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

_NOW = datetime(2024, 6, 1, 10, 0, 0, tzinfo=timezone.utc)

_ADMIN_CLAIMS = TokenClaims(user_id="admin-001", email="admin@example.com", groups=["admin"])
_USER_CLAIMS = TokenClaims(user_id="user-001", email="user@example.com", groups=[])

_SAMPLE_CHUNKS = [
    DocumentChunk(
        text="chunk one",
        embedding=[0.1] * 10,
        metadata=ChunkMetadata(source_filename="report.pdf", page_number=0),
    ),
    DocumentChunk(
        text="chunk two",
        embedding=[0.2] * 10,
        metadata=ChunkMetadata(source_filename="report.pdf", page_number=1),
    ),
]


def _override_admin():
    """Override auth dependency to return admin claims."""
    from app.api.dependencies import get_current_user, require_admin
    app.dependency_overrides[get_current_user] = lambda: _ADMIN_CLAIMS
    app.dependency_overrides[require_admin] = lambda: _ADMIN_CLAIMS


def _override_user():
    """Override auth dependency to return regular user claims (non-admin)."""
    from app.api.dependencies import get_current_user
    app.dependency_overrides[get_current_user] = lambda: _USER_CLAIMS
    # Don't override require_admin — let it run and reject


def _clear_overrides():
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    _clear_overrides()


# ---------------------------------------------------------------------------
# POST /api/admin/documents
# ---------------------------------------------------------------------------


class TestIngestDocument:
    @patch("app.api.routes.admin._get_vector_store")
    @patch("app.api.routes.admin._get_document_processor")
    @patch("app.api.routes.admin._get_s3_connector")
    @patch("app.api.routes.admin.mongodb")
    def test_successful_ingestion(self, mock_db, mock_s3_fn, mock_proc_fn, mock_vs_fn):
        _override_admin()
        client = TestClient(app)

        # Set up mocks
        mock_s3 = MagicMock()
        mock_s3.download_pdf.return_value = Path("/tmp/test.pdf")
        mock_s3_fn.return_value = mock_s3

        mock_proc = MagicMock()
        mock_proc.process.return_value = _SAMPLE_CHUNKS
        mock_proc_fn.return_value = mock_proc

        mock_vs = MagicMock()
        mock_vs_fn.return_value = mock_vs

        mock_docs = MagicMock()
        mock_db.documents = mock_docs

        resp = client.post(
            "/api/admin/documents",
            json={"s3_bucket": "my-bucket", "s3_key": "docs/report.pdf"},
        )

        assert resp.status_code == 201
        data = resp.json()
        assert data["filename"] == "report.pdf"
        assert data["chunk_count"] == 2
        assert data["status"] == "completed"
        assert "document_id" in data

        # Verify flow
        mock_s3.download_pdf.assert_called_once_with("my-bucket", "docs/report.pdf")
        mock_proc.process.assert_called_once()
        mock_vs.add_documents.assert_called_once_with(_SAMPLE_CHUNKS)
        # Metadata inserted then updated
        assert mock_docs.insert_one.call_count == 1
        assert mock_docs.update_one.call_count == 1

    @patch("app.api.routes.admin._get_s3_connector")
    @patch("app.api.routes.admin.mongodb")
    def test_s3_not_found(self, mock_db, mock_s3_fn):
        _override_admin()
        client = TestClient(app)

        mock_s3 = MagicMock()
        mock_s3.download_pdf.side_effect = S3NotFoundError("bucket", "key.pdf")
        mock_s3_fn.return_value = mock_s3
        mock_db.documents = MagicMock()

        resp = client.post(
            "/api/admin/documents",
            json={"s3_bucket": "bucket", "s3_key": "key.pdf"},
        )

        assert resp.status_code == 404
        # Verify status updated to failed
        mock_db.documents.update_one.assert_called_once()
        update_args = mock_db.documents.update_one.call_args
        assert update_args[0][1]["$set"]["status"] == "failed"

    @patch("app.api.routes.admin._get_s3_connector")
    @patch("app.api.routes.admin.mongodb")
    def test_s3_file_too_large(self, mock_db, mock_s3_fn):
        _override_admin()
        client = TestClient(app)

        mock_s3 = MagicMock()
        mock_s3.download_pdf.side_effect = S3FileTooLargeError(60 * 1024 * 1024)
        mock_s3_fn.return_value = mock_s3
        mock_db.documents = MagicMock()

        resp = client.post(
            "/api/admin/documents",
            json={"s3_bucket": "bucket", "s3_key": "big.pdf"},
        )

        assert resp.status_code == 413

    @patch("app.api.routes.admin._get_s3_connector")
    @patch("app.api.routes.admin.mongodb")
    def test_s3_access_error(self, mock_db, mock_s3_fn):
        _override_admin()
        client = TestClient(app)

        mock_s3 = MagicMock()
        mock_s3.download_pdf.side_effect = S3AccessError("Access denied")
        mock_s3_fn.return_value = mock_s3
        mock_db.documents = MagicMock()

        resp = client.post(
            "/api/admin/documents",
            json={"s3_bucket": "bucket", "s3_key": "secret.pdf"},
        )

        assert resp.status_code == 502

    @patch("app.api.routes.admin._get_document_processor")
    @patch("app.api.routes.admin._get_s3_connector")
    @patch("app.api.routes.admin.mongodb")
    def test_document_processing_error(self, mock_db, mock_s3_fn, mock_proc_fn):
        _override_admin()
        client = TestClient(app)

        mock_s3 = MagicMock()
        mock_s3.download_pdf.return_value = Path("/tmp/bad.pdf")
        mock_s3_fn.return_value = mock_s3

        mock_proc = MagicMock()
        mock_proc.process.side_effect = DocumentProcessingError(
            "NO_READABLE_CONTENT", "No readable text"
        )
        mock_proc_fn.return_value = mock_proc
        mock_db.documents = MagicMock()

        resp = client.post(
            "/api/admin/documents",
            json={"s3_bucket": "bucket", "s3_key": "empty.pdf"},
        )

        assert resp.status_code == 422
        assert "No readable text" in resp.json()["detail"]

    def test_invalid_s3_key_not_pdf(self):
        _override_admin()
        client = TestClient(app)

        resp = client.post(
            "/api/admin/documents",
            json={"s3_bucket": "bucket", "s3_key": "file.txt"},
        )

        assert resp.status_code == 422

    def test_unauthenticated_returns_401(self):
        _clear_overrides()
        client = TestClient(app)
        resp = client.post(
            "/api/admin/documents",
            json={"s3_bucket": "bucket", "s3_key": "doc.pdf"},
        )
        assert resp.status_code in (401, 403)


# ---------------------------------------------------------------------------
# GET /api/admin/documents
# ---------------------------------------------------------------------------


class TestListDocuments:
    @patch("app.api.routes.admin.mongodb")
    def test_returns_documents(self, mock_db):
        _override_admin()
        client = TestClient(app)

        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = [
            {
                "document_id": "doc-1",
                "filename": "report.pdf",
                "chunk_count": 5,
                "uploaded_at": _NOW,
                "status": "completed",
            },
            {
                "document_id": "doc-2",
                "filename": "guide.pdf",
                "chunk_count": 3,
                "uploaded_at": _NOW,
                "status": "processing",
            },
        ]
        mock_db.documents.find.return_value = mock_cursor

        resp = client.get("/api/admin/documents")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2
        assert data[0]["document_id"] == "doc-1"
        assert data[0]["filename"] == "report.pdf"
        assert data[0]["chunk_count"] == 5
        assert data[0]["status"] == "completed"
        assert data[1]["status"] == "processing"

    @patch("app.api.routes.admin.mongodb")
    def test_returns_empty_list(self, mock_db):
        _override_admin()
        client = TestClient(app)

        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = []
        mock_db.documents.find.return_value = mock_cursor

        resp = client.get("/api/admin/documents")

        assert resp.status_code == 200
        assert resp.json() == []

    def test_unauthenticated_returns_401(self):
        _clear_overrides()
        client = TestClient(app)
        resp = client.get("/api/admin/documents")
        assert resp.status_code in (401, 403)


# ---------------------------------------------------------------------------
# DELETE /api/admin/documents/{document_id}
# ---------------------------------------------------------------------------


class TestDeleteDocument:
    @patch("app.api.routes.admin._get_vector_store")
    @patch("app.api.routes.admin.mongodb")
    def test_deletes_document_and_embeddings(self, mock_db, mock_vs_fn):
        _override_admin()
        client = TestClient(app)

        mock_db.documents.find_one.return_value = {
            "document_id": "doc-1",
            "filename": "report.pdf",
        }
        mock_vs = MagicMock()
        mock_vs.delete_by_source.return_value = 5
        mock_vs_fn.return_value = mock_vs

        resp = client.delete("/api/admin/documents/doc-1")

        assert resp.status_code == 204
        mock_vs.delete_by_source.assert_called_once_with("report.pdf")
        mock_db.documents.delete_one.assert_called_once_with({"document_id": "doc-1"})

    @patch("app.api.routes.admin.mongodb")
    def test_not_found(self, mock_db):
        _override_admin()
        client = TestClient(app)

        mock_db.documents.find_one.return_value = None

        resp = client.delete("/api/admin/documents/nonexistent")

        assert resp.status_code == 404

    @patch("app.api.routes.admin._get_vector_store")
    @patch("app.api.routes.admin.mongodb")
    def test_continues_if_vector_store_fails(self, mock_db, mock_vs_fn):
        """Metadata should still be deleted even if vector store cleanup fails."""
        _override_admin()
        client = TestClient(app)

        mock_db.documents.find_one.return_value = {
            "document_id": "doc-1",
            "filename": "report.pdf",
        }
        mock_vs = MagicMock()
        mock_vs.delete_by_source.side_effect = RuntimeError("vector store down")
        mock_vs_fn.return_value = mock_vs

        resp = client.delete("/api/admin/documents/doc-1")

        assert resp.status_code == 204
        mock_db.documents.delete_one.assert_called_once_with({"document_id": "doc-1"})

    def test_unauthenticated_returns_401(self):
        _clear_overrides()
        client = TestClient(app)
        resp = client.delete("/api/admin/documents/doc-1")
        assert resp.status_code in (401, 403)
