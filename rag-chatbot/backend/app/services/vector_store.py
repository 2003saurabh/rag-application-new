"""Vector store abstraction with FAISS and MongoDB Atlas backends.

Provides a pluggable vector store interface (VectorStoreBase) and concrete
implementations: FAISS (disk-persisted) and MongoDB Atlas Vector Search.
Includes a factory function to instantiate the configured backend.
"""

import json
import logging
import os
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path

import faiss
import numpy as np
from pymongo.collection import Collection

from app.core.config import settings
from app.models.schemas import (
    ChunkMetadata,
    DocumentChunk,
    DocumentInfo,
    SearchResult,
)

logger = logging.getLogger(__name__)


class VectorStoreBase(ABC):
    """Abstract base class defining the vector store interface."""

    @abstractmethod
    def add_documents(self, chunks: list[DocumentChunk]) -> None:
        """Index document chunks with their embeddings.

        New documents are merged into the existing index without removing
        previously indexed documents (additive indexing).
        """
        ...

    @abstractmethod
    def similarity_search(self, query: str, k: int = 5) -> list[SearchResult]:
        """Return the top-k most similar chunks for a query embedding.

        Results are ranked by descending cosine similarity score.
        """
        ...

    @abstractmethod
    def delete_by_source(self, source_filename: str) -> int:
        """Remove all chunks associated with *source_filename*.

        Returns the number of chunks deleted.
        """
        ...

    @abstractmethod
    def list_sources(self) -> list[DocumentInfo]:
        """List all distinct source documents currently in the store."""
        ...



class FAISSVectorStore(VectorStoreBase):
    """FAISS-backed vector store with disk persistence.

    Stores a flat inner-product index (IndexFlatIP) over L2-normalised vectors
    so that inner-product scores equal cosine similarity.  Document metadata is
    kept in a parallel dict keyed by integer FAISS id and serialised to a JSON
    sidecar file next to the FAISS index.

    Parameters
    ----------
    index_path:
        Directory where ``index.faiss`` and ``metadata.json`` are persisted.
    embedding_dim:
        Dimensionality of the embedding vectors.  Defaults to 1024 (Titan
        Embed v2).
    """

    _FAISS_FILE = "index.faiss"
    _META_FILE = "metadata.json"

    def __init__(self, index_path: str, embedding_dim: int = 1024) -> None:
        self._index_path = Path(index_path)
        self._embedding_dim = embedding_dim

        # id -> {text, source_filename, page_number, added_at}
        self._metadata: dict[int, dict] = {}
        self._next_id: int = 0
        self._index: faiss.IndexFlatIP = faiss.IndexFlatIP(embedding_dim)

        # Wrap in IndexIDMap so we can assign our own int64 ids.
        self._id_index: faiss.IndexIDMap = faiss.IndexIDMap(self._index)

        self._load_if_exists()

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def add_documents(self, chunks: list[DocumentChunk]) -> None:
        """Add *chunks* to the index (additive – existing docs are kept)."""
        if not chunks:
            return

        dim = len(chunks[0].embedding)
        if dim != self._embedding_dim:
            raise ValueError(
                f"Embedding dimension mismatch: expected {self._embedding_dim}, "
                f"got {dim}"
            )

        vectors = np.array(
            [c.embedding for c in chunks], dtype=np.float32
        )
        # L2-normalise so inner-product == cosine similarity
        faiss.normalize_L2(vectors)

        ids = np.array(
            [self._next_id + i for i in range(len(chunks))], dtype=np.int64
        )

        self._id_index.add_with_ids(vectors, ids)

        for i, chunk in enumerate(chunks):
            doc_id = int(ids[i])
            self._metadata[doc_id] = {
                "text": chunk.text,
                "source_filename": chunk.metadata.source_filename,
                "page_number": chunk.metadata.page_number,
                "added_at": datetime.now(timezone.utc).isoformat(),
            }

        self._next_id += len(chunks)
        self._persist()
        logger.info("Added %d chunks to FAISS index", len(chunks))

    def similarity_search(self, query: str, k: int = 5) -> list[SearchResult]:
        """Search using a pre-computed query embedding passed as *query*.

        Despite the parameter name being ``query: str`` (to satisfy the ABC
        contract), callers must pass a JSON-encoded list[float] representing
        the query embedding.  This keeps the interface compatible with
        higher-level orchestration that resolves the embedding before calling
        the store.
        """
        if self._id_index.ntotal == 0:
            return []

        query_vec = np.array(json.loads(query), dtype=np.float32).reshape(1, -1)
        faiss.normalize_L2(query_vec)

        # Clamp k to the number of indexed vectors
        effective_k = min(k, self._id_index.ntotal)
        scores, ids = self._id_index.search(query_vec, effective_k)

        results: list[SearchResult] = []
        for score, doc_id in zip(scores[0], ids[0]):
            if doc_id == -1:
                continue
            meta = self._metadata.get(int(doc_id))
            if meta is None:
                continue
            results.append(
                SearchResult(
                    text=meta["text"],
                    metadata=ChunkMetadata(
                        source_filename=meta["source_filename"],
                        page_number=meta["page_number"],
                    ),
                    score=float(score),
                )
            )

        return results

    def delete_by_source(self, source_filename: str) -> int:
        """Delete all chunks whose source matches *source_filename*."""
        ids_to_remove = [
            doc_id
            for doc_id, meta in self._metadata.items()
            if meta["source_filename"] == source_filename
        ]

        if not ids_to_remove:
            return 0

        id_array = np.array(ids_to_remove, dtype=np.int64)
        self._id_index.remove_ids(id_array)

        for doc_id in ids_to_remove:
            del self._metadata[doc_id]

        self._persist()
        logger.info(
            "Deleted %d chunks for source '%s'", len(ids_to_remove), source_filename
        )
        return len(ids_to_remove)

    def list_sources(self) -> list[DocumentInfo]:
        """Return one ``DocumentInfo`` per distinct source filename."""
        source_map: dict[str, dict] = {}
        for meta in self._metadata.values():
            fname = meta["source_filename"]
            if fname not in source_map:
                source_map[fname] = {
                    "filename": fname,
                    "chunk_count": 0,
                    "earliest": meta["added_at"],
                }
            source_map[fname]["chunk_count"] += 1
            if meta["added_at"] < source_map[fname]["earliest"]:
                source_map[fname]["earliest"] = meta["added_at"]

        results: list[DocumentInfo] = []
        for fname, info in source_map.items():
            results.append(
                DocumentInfo(
                    document_id=str(uuid.uuid5(uuid.NAMESPACE_URL, fname)),
                    filename=info["filename"],
                    chunk_count=info["chunk_count"],
                    uploaded_at=datetime.fromisoformat(info["earliest"]),
                    status="completed",
                )
            )
        return results

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------

    def _persist(self) -> None:
        """Write the FAISS index and metadata to disk."""
        self._index_path.mkdir(parents=True, exist_ok=True)
        faiss.write_index(
            self._id_index, str(self._index_path / self._FAISS_FILE)
        )
        with open(self._index_path / self._META_FILE, "w") as fh:
            json.dump(
                {"next_id": self._next_id, "metadata": {str(k): v for k, v in self._metadata.items()}},
                fh,
            )

    def _load_if_exists(self) -> None:
        """Restore index + metadata from disk if a previous save exists."""
        index_file = self._index_path / self._FAISS_FILE
        meta_file = self._index_path / self._META_FILE

        if not index_file.exists() or not meta_file.exists():
            return

        try:
            self._id_index = faiss.read_index(str(index_file))
            with open(meta_file) as fh:
                data = json.load(fh)
            self._next_id = data.get("next_id", 0)
            self._metadata = {int(k): v for k, v in data.get("metadata", {}).items()}
            logger.info(
                "Loaded FAISS index with %d vectors from %s",
                self._id_index.ntotal,
                index_file,
            )
        except Exception:
            logger.exception("Failed to load FAISS index – starting fresh")
            self._index = faiss.IndexFlatIP(self._embedding_dim)
            self._id_index = faiss.IndexIDMap(self._index)
            self._metadata = {}
            self._next_id = 0



class MongoAtlasVectorStore(VectorStoreBase):
    """MongoDB Atlas Vector Search backend.

    Stores document chunks with their embeddings in a MongoDB collection and
    uses the ``$vectorSearch`` aggregation stage for similarity queries.

    Parameters
    ----------
    collection:
        A ``pymongo.collection.Collection`` instance (e.g. ``db["vector_embeddings"]``).
    index_name:
        The name of the Atlas Vector Search index defined on the collection.
        Defaults to ``"vector_index"``.
    embedding_dim:
        Dimensionality of the embedding vectors.  Defaults to 1024 (Titan
        Embed v2).
    """

    def __init__(
        self,
        collection: Collection,
        index_name: str = "vector_index",
        embedding_dim: int = 1024,
    ) -> None:
        self._collection = collection
        self._index_name = index_name
        self._embedding_dim = embedding_dim

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def add_documents(self, chunks: list[DocumentChunk]) -> None:
        """Insert *chunks* into the MongoDB collection (additive)."""
        if not chunks:
            return

        dim = len(chunks[0].embedding)
        if dim != self._embedding_dim:
            raise ValueError(
                f"Embedding dimension mismatch: expected {self._embedding_dim}, "
                f"got {dim}"
            )

        docs = []
        now = datetime.now(timezone.utc)
        for chunk in chunks:
            docs.append(
                {
                    "text": chunk.text,
                    "embedding": chunk.embedding,
                    "source_filename": chunk.metadata.source_filename,
                    "page_number": chunk.metadata.page_number,
                    "added_at": now,
                }
            )

        self._collection.insert_many(docs)
        logger.info("Added %d chunks to MongoDB Atlas vector store", len(docs))

    def similarity_search(self, query: str, k: int = 5) -> list[SearchResult]:
        """Search using ``$vectorSearch`` aggregation.

        *query* must be a JSON-encoded ``list[float]`` representing the query
        embedding (same contract as the FAISS backend).
        """
        query_vec = json.loads(query)

        if self._collection.count_documents({}) == 0:
            return []

        pipeline = [
            {
                "$vectorSearch": {
                    "index": self._index_name,
                    "path": "embedding",
                    "queryVector": query_vec,
                    "numCandidates": max(k * 10, 100),
                    "limit": k,
                }
            },
            {
                "$addFields": {
                    "score": {"$meta": "vectorSearchScore"},
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "text": 1,
                    "source_filename": 1,
                    "page_number": 1,
                    "score": 1,
                }
            },
        ]

        results: list[SearchResult] = []
        for doc in self._collection.aggregate(pipeline):
            results.append(
                SearchResult(
                    text=doc["text"],
                    metadata=ChunkMetadata(
                        source_filename=doc["source_filename"],
                        page_number=doc["page_number"],
                    ),
                    score=float(doc["score"]),
                )
            )

        return results

    def delete_by_source(self, source_filename: str) -> int:
        """Remove all chunks whose source matches *source_filename*."""
        result = self._collection.delete_many(
            {"source_filename": source_filename}
        )
        deleted = result.deleted_count
        if deleted:
            logger.info(
                "Deleted %d chunks for source '%s' from MongoDB Atlas",
                deleted,
                source_filename,
            )
        return deleted

    def list_sources(self) -> list[DocumentInfo]:
        """Return one ``DocumentInfo`` per distinct source filename."""
        pipeline = [
            {
                "$group": {
                    "_id": "$source_filename",
                    "chunk_count": {"$sum": 1},
                    "earliest": {"$min": "$added_at"},
                }
            },
            {"$sort": {"earliest": -1}},
        ]

        results: list[DocumentInfo] = []
        for doc in self._collection.aggregate(pipeline):
            fname = doc["_id"]
            results.append(
                DocumentInfo(
                    document_id=str(uuid.uuid5(uuid.NAMESPACE_URL, fname)),
                    filename=fname,
                    chunk_count=doc["chunk_count"],
                    uploaded_at=doc["earliest"],
                    status="completed",
                )
            )
        return results


def create_vector_store() -> VectorStoreBase:
    """Create and return the vector store backend based on configuration.

    Reads ``settings.VECTOR_STORE_BACKEND`` and returns the matching
    implementation:

    - ``"faiss"`` → :class:`FAISSVectorStore`
    - ``"mongo_atlas"`` → :class:`MongoAtlasVectorStore`

    Raises
    ------
    ValueError
        If the configured backend value is not recognised.
    """
    backend = settings.VECTOR_STORE_BACKEND

    if backend == "faiss":
        return FAISSVectorStore(settings.FAISS_INDEX_PATH)

    if backend == "mongo_atlas":
        from app.core.database import mongodb

        return MongoAtlasVectorStore(mongodb.db["vector_embeddings"])

    raise ValueError(
        f"Unknown VECTOR_STORE_BACKEND: {backend!r}. "
        f"Expected 'faiss' or 'mongo_atlas'."
    )
