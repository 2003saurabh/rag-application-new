"""Unit tests for Pydantic request/response models."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models.schemas import (
    ChatMessageRequest,
    ChatMessageResponse,
    ChunkMetadata,
    ConversationHistory,
    ConversationSummary,
    DocumentChunk,
    DocumentIngestRequest,
    DocumentIngestResponse,
    DocumentInfo,
    ErrorDetail,
    ErrorResponse,
    MessageItem,
    SearchResult,
    SourceReference,
)


class TestChatMessageRequest:
    def test_valid_message(self):
        req = ChatMessageRequest(message="Hello")
        assert req.message == "Hello"

    def test_empty_message_rejected(self):
        with pytest.raises(ValidationError):
            ChatMessageRequest(message="")

    def test_max_length_message(self):
        msg = "a" * 10000
        req = ChatMessageRequest(message=msg)
        assert len(req.message) == 10000

    def test_exceeds_max_length_rejected(self):
        with pytest.raises(ValidationError):
            ChatMessageRequest(message="a" * 10001)

    def test_missing_message_rejected(self):
        with pytest.raises(ValidationError):
            ChatMessageRequest()


class TestDocumentIngestRequest:
    def test_valid_pdf_key(self):
        req = DocumentIngestRequest(s3_bucket="my-bucket", s3_key="docs/file.pdf")
        assert req.s3_key == "docs/file.pdf"

    def test_non_pdf_key_rejected(self):
        with pytest.raises(ValidationError):
            DocumentIngestRequest(s3_bucket="my-bucket", s3_key="docs/file.txt")

    def test_missing_bucket_rejected(self):
        with pytest.raises(ValidationError):
            DocumentIngestRequest(s3_key="file.pdf")

    def test_missing_key_rejected(self):
        with pytest.raises(ValidationError):
            DocumentIngestRequest(s3_bucket="my-bucket")


class TestErrorResponse:
    def test_error_detail_fields(self):
        detail = ErrorDetail(
            code="UNAUTHORIZED",
            message="Invalid token",
            correlation_id="abc-123",
        )
        assert detail.code == "UNAUTHORIZED"
        assert detail.message == "Invalid token"
        assert detail.correlation_id == "abc-123"

    def test_error_response_wraps_detail(self):
        resp = ErrorResponse(
            detail=ErrorDetail(
                code="NOT_FOUND",
                message="Resource not found",
                correlation_id="xyz-789",
            )
        )
        assert resp.detail.code == "NOT_FOUND"


class TestSourceReference:
    def test_valid_reference(self):
        ref = SourceReference(filename="doc.pdf", page_number=3)
        assert ref.filename == "doc.pdf"
        assert ref.page_number == 3


class TestChatMessageResponse:
    def test_response_with_sources(self):
        resp = ChatMessageResponse(
            content="Answer text",
            source_references=[
                SourceReference(filename="doc.pdf", page_number=1)
            ],
        )
        assert resp.content == "Answer text"
        assert len(resp.source_references) == 1

    def test_response_empty_sources(self):
        resp = ChatMessageResponse(content="Answer", source_references=[])
        assert resp.source_references == []


class TestMessageItem:
    def test_user_message(self):
        now = datetime.now(timezone.utc)
        item = MessageItem(role="user", content="Hi", timestamp=now)
        assert item.role == "user"
        assert item.source_references == []

    def test_invalid_role_rejected(self):
        with pytest.raises(ValidationError):
            MessageItem(
                role="system",
                content="Hi",
                timestamp=datetime.now(timezone.utc),
            )


class TestConversationSummary:
    def test_valid_summary(self):
        now = datetime.now(timezone.utc)
        summary = ConversationSummary(
            conversation_id="conv-1",
            title="My Chat",
            created_at=now,
            updated_at=now,
        )
        assert summary.conversation_id == "conv-1"


class TestConversationHistory:
    def test_empty_messages(self):
        history = ConversationHistory(conversation_id="conv-1", messages=[])
        assert history.messages == []


class TestDocumentInfo:
    def test_valid_info(self):
        info = DocumentInfo(
            document_id="doc-1",
            filename="report.pdf",
            chunk_count=42,
            uploaded_at=datetime.now(timezone.utc),
            status="completed",
        )
        assert info.chunk_count == 42


class TestDocumentIngestResponse:
    def test_valid_response(self):
        resp = DocumentIngestResponse(
            document_id="doc-1",
            filename="report.pdf",
            chunk_count=10,
            status="processing",
        )
        assert resp.status == "processing"


class TestChunkMetadata:
    def test_valid_metadata(self):
        meta = ChunkMetadata(source_filename="doc.pdf", page_number=5)
        assert meta.source_filename == "doc.pdf"
        assert meta.page_number == 5


class TestDocumentChunk:
    def test_valid_chunk(self):
        chunk = DocumentChunk(
            text="Some text",
            embedding=[0.1, 0.2, 0.3],
            metadata=ChunkMetadata(source_filename="doc.pdf", page_number=1),
        )
        assert chunk.text == "Some text"
        assert len(chunk.embedding) == 3


class TestSearchResult:
    def test_valid_result(self):
        result = SearchResult(
            text="Relevant text",
            metadata=ChunkMetadata(source_filename="doc.pdf", page_number=2),
            score=0.95,
        )
        assert result.score == 0.95
