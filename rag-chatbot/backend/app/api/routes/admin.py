"""Admin document management endpoints."""

import logging
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import require_admin
from app.core.config import settings
from app.core.database import mongodb
from app.models.schemas import (
    DocumentIngestRequest,
    DocumentIngestResponse,
    DocumentInfo,
)
from app.services.auth import TokenClaims
from app.services.exceptions import DocumentProcessingError
from app.services.s3_connector import (
    S3AccessError,
    S3Connector,
    S3FileTooLargeError,
    S3NotFoundError,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _get_s3_connector() -> S3Connector:
    """Return an S3Connector using the default boto3 client."""
    import boto3

    client = boto3.client("s3", region_name=settings.AWS_REGION)
    return S3Connector(client)


def _get_document_processor():
    """Return a DocumentProcessor with the configured embedding model."""
    from langchain_aws import BedrockEmbeddings

    from app.services.document_processor import DocumentProcessor

    embedding_model = BedrockEmbeddings(
        model_id=settings.BEDROCK_EMBED_MODEL_ID,
        region_name=settings.AWS_REGION,
    )
    return DocumentProcessor(
        embedding_model=embedding_model,
        chunk_size=settings.CHUNK_SIZE,
        chunk_overlap=settings.CHUNK_OVERLAP,
    )


def _get_vector_store():
    """Return the configured vector store backend."""
    from app.services.vector_store import create_vector_store

    return create_vector_store()


@router.post("/documents", response_model=DocumentIngestResponse, status_code=status.HTTP_201_CREATED)
async def ingest_document(
    body: DocumentIngestRequest,
    claims: TokenClaims = Depends(require_admin),
) -> DocumentIngestResponse:
    """Ingest a PDF document from S3: download, process, index, store metadata.

    Flow:
    1. Create document metadata record with status "processing"
    2. Download PDF from S3
    3. Process PDF (extract text, chunk, embed)
    4. Index chunks in vector store
    5. Update metadata to "completed" with chunk_count
    On failure: update status to "failed" with error_message
    """
    document_id = str(uuid.uuid4())
    filename = body.s3_key.rsplit("/", 1)[-1]
    now = datetime.now(timezone.utc)

    # 1. Create metadata record with "processing" status
    doc_record = {
        "document_id": document_id,
        "filename": filename,
        "s3_bucket": body.s3_bucket,
        "s3_key": body.s3_key,
        "chunk_count": 0,
        "file_size_bytes": 0,
        "uploaded_by": claims.user_id,
        "uploaded_at": now,
        "status": "processing",
        "error_message": None,
    }
    mongodb.documents.insert_one(doc_record)

    local_path = None
    try:
        # 2. Download PDF from S3
        s3 = _get_s3_connector()
        local_path = s3.download_pdf(body.s3_bucket, body.s3_key)

        # 3. Process PDF
        processor = _get_document_processor()
        chunks = processor.process(str(local_path), filename)

        # 4. Index chunks in vector store
        vector_store = _get_vector_store()
        vector_store.add_documents(chunks)

        # 5. Update metadata to "completed"
        chunk_count = len(chunks)
        mongodb.documents.update_one(
            {"document_id": document_id},
            {"$set": {"status": "completed", "chunk_count": chunk_count}},
        )

        logger.info(
            "Document '%s' ingested successfully: %d chunks",
            filename,
            chunk_count,
        )
        return DocumentIngestResponse(
            document_id=document_id,
            filename=filename,
            chunk_count=chunk_count,
            status="completed",
        )

    except S3NotFoundError:
        mongodb.documents.update_one(
            {"document_id": document_id},
            {"$set": {"status": "failed", "error_message": "S3 object not found"}},
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="S3 object not found",
        )
    except S3FileTooLargeError as exc:
        mongodb.documents.update_one(
            {"document_id": document_id},
            {"$set": {"status": "failed", "error_message": str(exc)}},
        )
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        )
    except S3AccessError as exc:
        mongodb.documents.update_one(
            {"document_id": document_id},
            {"$set": {"status": "failed", "error_message": "S3 access error"}},
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="S3 access error",
        )
    except DocumentProcessingError as exc:
        mongodb.documents.update_one(
            {"document_id": document_id},
            {"$set": {"status": "failed", "error_message": exc.message}},
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.message,
        )
    except Exception as exc:
        logger.exception("Unexpected error during document ingestion")
        mongodb.documents.update_one(
            {"document_id": document_id},
            {"$set": {"status": "failed", "error_message": "Internal processing error"}},
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal processing error",
        )
    finally:
        # Clean up temp file
        if local_path and os.path.exists(local_path):
            os.unlink(local_path)


@router.get("/documents", response_model=list[DocumentInfo])
async def list_documents(
    claims: TokenClaims = Depends(require_admin),
) -> list[DocumentInfo]:
    """List all indexed documents, ordered by upload date descending."""
    cursor = mongodb.documents.find(
        {},
        {"_id": 0},
    ).sort("uploaded_at", -1)

    results: list[DocumentInfo] = []
    for doc in cursor:
        results.append(
            DocumentInfo(
                document_id=doc["document_id"],
                filename=doc["filename"],
                chunk_count=doc.get("chunk_count", 0),
                uploaded_at=doc["uploaded_at"],
                status=doc["status"],
            )
        )
    return results


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str,
    claims: TokenClaims = Depends(require_admin),
) -> None:
    """Delete a document and all its embeddings from the vector store."""
    doc = mongodb.documents.find_one({"document_id": document_id})
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )

    # Delete embeddings from vector store
    try:
        vector_store = _get_vector_store()
        vector_store.delete_by_source(doc["filename"])
    except Exception:
        logger.exception(
            "Failed to delete embeddings for document '%s'", doc["filename"]
        )
        # Continue with metadata deletion even if vector store cleanup fails

    # Delete metadata from MongoDB
    mongodb.documents.delete_one({"document_id": document_id})
    logger.info("Document '%s' (id=%s) deleted", doc["filename"], document_id)
