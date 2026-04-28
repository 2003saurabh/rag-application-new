"""PDF document processing: text extraction, chunking, and embedding generation."""

import logging

from langchain_aws import BedrockEmbeddings
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.models.schemas import ChunkMetadata, DocumentChunk
from app.services.exceptions import DocumentProcessingError

logger = logging.getLogger(__name__)


class DocumentProcessor:
    """Loads a PDF, splits it into chunks, generates embeddings, and returns DocumentChunks."""

    def __init__(
        self,
        embedding_model: BedrockEmbeddings,
        chunk_size: int = 1000,
        chunk_overlap: int = 200,
    ) -> None:
        self.embedding_model = embedding_model
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    def process(self, pdf_path: str, source_filename: str) -> list[DocumentChunk]:
        """Extract text from a PDF, chunk it, embed each chunk, and return DocumentChunks.

        Args:
            pdf_path: Local filesystem path to the PDF file.
            source_filename: Original filename used in chunk metadata.

        Returns:
            List of DocumentChunk with text, embedding, and metadata.

        Raises:
            DocumentProcessingError: With INVALID_DOCUMENT code if the PDF cannot be
                parsed, or NO_READABLE_CONTENT code if no text is extractable.
        """
        # 1. Load PDF pages
        pages = self._load_pdf(pdf_path)

        # 2. Validate that at least some text exists
        full_text = "".join(page.page_content for page in pages)
        if not full_text.strip():
            raise DocumentProcessingError(
                error_code="NO_READABLE_CONTENT",
                message=f"The document '{source_filename}' contains no readable text content.",
            )

        # 3. Split each page into chunks, preserving page number metadata
        raw_chunks: list[tuple[str, int]] = []  # (text, page_number)
        for page in pages:
            if not page.page_content.strip():
                continue
            page_number = page.metadata.get("page", 0)
            splits = self.text_splitter.split_text(page.page_content)
            for split_text in splits:
                raw_chunks.append((split_text, page_number))

        if not raw_chunks:
            raise DocumentProcessingError(
                error_code="NO_READABLE_CONTENT",
                message=f"The document '{source_filename}' produced no text chunks after splitting.",
            )

        # 4. Generate embeddings for all chunk texts in one batch call
        texts = [chunk_text for chunk_text, _ in raw_chunks]
        logger.info(
            "Generating embeddings for %d chunks from '%s'",
            len(texts),
            source_filename,
        )
        embeddings = self.embedding_model.embed_documents(texts)

        # 5. Assemble DocumentChunk objects
        document_chunks: list[DocumentChunk] = []
        for (chunk_text, page_number), embedding in zip(raw_chunks, embeddings):
            document_chunks.append(
                DocumentChunk(
                    text=chunk_text,
                    embedding=embedding,
                    metadata=ChunkMetadata(
                        source_filename=source_filename,
                        page_number=page_number,
                    ),
                )
            )

        logger.info(
            "Processed '%s': %d pages → %d chunks",
            source_filename,
            len(pages),
            len(document_chunks),
        )
        return document_chunks

    def _load_pdf(self, pdf_path: str) -> list:
        """Load PDF pages using PyPDFLoader.

        Raises:
            DocumentProcessingError: With INVALID_DOCUMENT code on any loading failure.
        """
        try:
            loader = PyPDFLoader(pdf_path)
            return loader.load()
        except Exception as exc:
            raise DocumentProcessingError(
                error_code="INVALID_DOCUMENT",
                message=f"Failed to load PDF: {exc}",
            ) from exc
