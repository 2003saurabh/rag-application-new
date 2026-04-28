"""Pydantic request/response models for the RAG Chatbot API."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# --- Error Response ---


class ErrorDetail(BaseModel):
    """Structured error detail returned in API error responses."""

    code: str
    message: str
    correlation_id: str


class ErrorResponse(BaseModel):
    """Wrapper for error responses following the API error format."""

    detail: ErrorDetail


# --- Chat ---


class ChatMessageRequest(BaseModel):
    """Incoming chat message from a user."""

    message: str = Field(..., min_length=1, max_length=10000)


class SourceReference(BaseModel):
    """Reference to a source document page used in a response."""

    filename: str
    page_number: int


class ChatMessageResponse(BaseModel):
    """Response payload for a chat message."""

    content: str
    source_references: list[SourceReference]



class MessageItem(BaseModel):
    """A single message within a conversation history."""

    role: Literal["user", "assistant"]
    content: str
    source_references: list[SourceReference] = []
    timestamp: datetime


class ConversationSummary(BaseModel):
    """Summary of a conversation for listing purposes."""

    conversation_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationHistory(BaseModel):
    """Full conversation history with all messages."""

    conversation_id: str
    messages: list[MessageItem]


# --- Admin / Document Management ---


class DocumentIngestRequest(BaseModel):
    """Request to ingest a PDF document from S3."""

    s3_bucket: str
    s3_key: str = Field(..., pattern=r".*\.pdf$")


class DocumentInfo(BaseModel):
    """Metadata about an indexed document."""

    document_id: str
    filename: str
    chunk_count: int
    uploaded_at: datetime
    status: str


class DocumentIngestResponse(BaseModel):
    """Response after a document ingestion request."""

    document_id: str
    filename: str
    chunk_count: int
    status: str


# --- Internal / Pipeline ---


class ChunkMetadata(BaseModel):
    """Metadata attached to a document chunk."""

    source_filename: str
    page_number: int


class DocumentChunk(BaseModel):
    """A chunk of text extracted from a document with its embedding and metadata."""

    text: str
    embedding: list[float]
    metadata: ChunkMetadata


class SearchResult(BaseModel):
    """A single result from a vector similarity search."""

    text: str
    metadata: ChunkMetadata
    score: float
