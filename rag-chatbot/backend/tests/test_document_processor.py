"""Unit tests for DocumentProcessor with mocked embeddings."""

import os
import tempfile
from unittest.mock import MagicMock, patch

import pytest

from app.models.schemas import DocumentChunk
from app.services.document_processor import DocumentProcessor
from app.services.exceptions import DocumentProcessingError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_processor(
    embed_return: list[list[float]] | None = None,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> DocumentProcessor:
    """Create a DocumentProcessor with a mocked BedrockEmbeddings model."""
    mock_embeddings = MagicMock()
    if embed_return is not None:
        mock_embeddings.embed_documents.return_value = embed_return
    else:
        # Default: return a dummy 3-dim vector per text
        mock_embeddings.embed_documents.side_effect = (
            lambda texts: [[0.1, 0.2, 0.3]] * len(texts)
        )
    return DocumentProcessor(
        embedding_model=mock_embeddings,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )


def _create_temp_pdf_with_text(text_pages: list[str]) -> str:
    """Create a real PDF file with the given text on each page using reportlab or fpdf.

    Falls back to a minimal raw-PDF approach that doesn't need extra libraries.
    """
    # We'll build a minimal valid PDF by hand so we don't need reportlab/fpdf.
    # For multi-page support we use pypdf's PdfWriter.
    from pypdf import PdfWriter, PageObject
    from pypdf.generic import (
        ArrayObject,
        DictionaryObject,
        NameObject,
        NumberObject,
        TextStringObject,
        StreamObject,
    )
    import io

    writer = PdfWriter()
    for page_text in text_pages:
        # Encode text for PDF stream (escape special chars)
        safe = (
            page_text.replace("\\", "\\\\")
            .replace("(", "\\(")
            .replace(")", "\\)")
        )
        stream_data = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET"

        page = PageObject.create_blank_page(width=612, height=792)

        # Build a minimal font dictionary
        font_dict = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        resources = DictionaryObject(
            {
                NameObject("/Font"): DictionaryObject(
                    {NameObject("/F1"): font_dict}
                )
            }
        )
        page[NameObject("/Resources")] = resources

        # Create content stream
        content_stream = StreamObject()
        content_stream.set_data(stream_data.encode("latin-1"))
        page[NameObject("/Contents")] = content_stream

        writer.add_page(page)

    fd, path = tempfile.mkstemp(suffix=".pdf")
    with os.fdopen(fd, "wb") as f:
        writer.write(f)
    return path


def _create_empty_pdf() -> str:
    """Create a valid PDF with a blank page (no text content)."""
    from pypdf import PdfWriter, PageObject

    writer = PdfWriter()
    writer.add_page(PageObject.create_blank_page(width=612, height=792))
    fd, path = tempfile.mkstemp(suffix=".pdf")
    with os.fdopen(fd, "wb") as f:
        writer.write(f)
    return path


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestDocumentProcessorProcess:
    """Tests for DocumentProcessor.process()."""

    def test_single_page_pdf_returns_chunks(self):
        """A single-page PDF with text produces DocumentChunk objects."""
        pdf_path = _create_temp_pdf_with_text(["Hello world, this is a test document."])
        try:
            processor = _make_processor()
            chunks = processor.process(pdf_path, "test.pdf")

            assert len(chunks) >= 1
            for chunk in chunks:
                assert isinstance(chunk, DocumentChunk)
                assert chunk.text.strip()
                assert chunk.metadata.source_filename == "test.pdf"
                assert chunk.metadata.page_number >= 0
                assert chunk.embedding == [0.1, 0.2, 0.3]
        finally:
            os.unlink(pdf_path)

    def test_multi_page_pdf_preserves_page_numbers(self):
        """Chunks from different pages carry the correct page_number metadata."""
        pdf_path = _create_temp_pdf_with_text(
            ["Page zero content here.", "Page one content here."]
        )
        try:
            processor = _make_processor()
            chunks = processor.process(pdf_path, "multi.pdf")

            page_numbers = {c.metadata.page_number for c in chunks}
            # Should have chunks from page 0 and page 1
            assert 0 in page_numbers
            assert 1 in page_numbers
        finally:
            os.unlink(pdf_path)

    def test_source_filename_attached_to_all_chunks(self):
        """Every chunk carries the provided source_filename."""
        pdf_path = _create_temp_pdf_with_text(["Some content."])
        try:
            processor = _make_processor()
            chunks = processor.process(pdf_path, "report.pdf")

            for chunk in chunks:
                assert chunk.metadata.source_filename == "report.pdf"
        finally:
            os.unlink(pdf_path)

    def test_embeddings_called_once_with_all_texts(self):
        """embed_documents is called exactly once with all chunk texts."""
        pdf_path = _create_temp_pdf_with_text(["Some text for embedding."])
        try:
            processor = _make_processor()
            chunks = processor.process(pdf_path, "embed_test.pdf")

            processor.embedding_model.embed_documents.assert_called_once()
            call_args = processor.embedding_model.embed_documents.call_args[0][0]
            assert len(call_args) == len(chunks)
        finally:
            os.unlink(pdf_path)

    def test_custom_chunk_size_and_overlap(self):
        """Processor respects custom chunk_size and chunk_overlap."""
        long_text = "word " * 500  # ~2500 chars
        pdf_path = _create_temp_pdf_with_text([long_text])
        try:
            processor = _make_processor(chunk_size=200, chunk_overlap=50)
            chunks = processor.process(pdf_path, "long.pdf")

            # With 2500 chars and chunk_size=200, we should get multiple chunks
            assert len(chunks) > 1
            for chunk in chunks:
                # RecursiveCharacterTextSplitter may slightly exceed chunk_size
                # but should be in the right ballpark
                assert len(chunk.text) <= 250  # generous upper bound
        finally:
            os.unlink(pdf_path)


class TestDocumentProcessorErrors:
    """Tests for error handling in DocumentProcessor."""

    def test_empty_pdf_raises_no_readable_content(self):
        """A PDF with no text raises DocumentProcessingError with NO_READABLE_CONTENT."""
        pdf_path = _create_empty_pdf()
        try:
            processor = _make_processor()
            with pytest.raises(DocumentProcessingError) as exc_info:
                processor.process(pdf_path, "empty.pdf")

            assert exc_info.value.error_code == "NO_READABLE_CONTENT"
        finally:
            os.unlink(pdf_path)

    def test_nonexistent_file_raises_invalid_document(self):
        """A path to a non-existent file raises DocumentProcessingError with INVALID_DOCUMENT."""
        processor = _make_processor()
        with pytest.raises(DocumentProcessingError) as exc_info:
            processor.process("/tmp/nonexistent_abc123.pdf", "ghost.pdf")

        assert exc_info.value.error_code == "INVALID_DOCUMENT"

    def test_corrupted_file_raises_invalid_document(self):
        """A file that is not a valid PDF raises DocumentProcessingError with INVALID_DOCUMENT."""
        fd, path = tempfile.mkstemp(suffix=".pdf")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(b"this is not a pdf at all")

            processor = _make_processor()
            with pytest.raises(DocumentProcessingError) as exc_info:
                processor.process(path, "corrupted.pdf")

            assert exc_info.value.error_code == "INVALID_DOCUMENT"
        finally:
            os.unlink(path)

    def test_error_code_field_accessible(self):
        """DocumentProcessingError exposes error_code and message attributes."""
        err = DocumentProcessingError("TEST_CODE", "test message")
        assert err.error_code == "TEST_CODE"
        assert err.message == "test message"
        assert str(err) == "test message"
