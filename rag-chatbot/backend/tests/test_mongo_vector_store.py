"""Unit tests for the MongoAtlasVectorStore backend."""

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from app.models.schemas import ChunkMetadata, DocumentChunk, SearchResult
from app.services.vector_store import MongoAtlasVectorStore, VectorStoreBase


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

EMBED_DIM = 8


def _make_chunk(
    text: str,
    source: str = "test.pdf",
    page: int = 1,
    embedding: list[float] | None = None,
) -> DocumentChunk:
    if embedding is None:
        embedding = np.random.default_rng().standard_normal(EMBED_DIM).tolist()
    return DocumentChunk(
        text=text,
        embedding=embedding,
        metadata=ChunkMetadata(source_filename=source, page_number=page),
    )


def _query_embedding(vec: list[float] | None = None) -> str:
    if vec is None:
        vec = np.random.default_rng().standard_normal(EMBED_DIM).tolist()
    return json.dumps(vec)


@pytest.fixture()
def mock_collection() -> MagicMock:
    return MagicMock()


@pytest.fixture()
def store(mock_collection: MagicMock) -> MongoAtlasVectorStore:
    return MongoAtlasVectorStore(
        collection=mock_collection,
        index_name="test_vector_index",
        embedding_dim=EMBED_DIM,
    )


# ---------------------------------------------------------------------------
# ABC contract
# ---------------------------------------------------------------------------


class TestMongoAtlasIsSubclass:
    def test_is_subclass_of_base(self):
        assert issubclass(MongoAtlasVectorStore, VectorStoreBase)


# ---------------------------------------------------------------------------
# add_documents
# ---------------------------------------------------------------------------


class TestAddDocuments:
    def test_add_single_chunk(self, store: MongoAtlasVectorStore, mock_collection: MagicMock):
        chunk = _make_chunk("hello world")
        store.add_documents([chunk])

        mock_collection.insert_many.assert_called_once()
        inserted = mock_collection.insert_many.call_args[0][0]
        assert len(inserted) == 1
        assert inserted[0]["text"] == "hello world"
        assert inserted[0]["source_filename"] == "test.pdf"
        assert inserted[0]["page_number"] == 1
        assert inserted[0]["embedding"] == chunk.embedding
        assert "added_at" in inserted[0]

    def test_add_multiple_chunks(self, store: MongoAtlasVectorStore, mock_collection: MagicMock):
        chunks = [_make_chunk(f"doc{i}", source=f"file{i}.pdf", page=i) for i in range(3)]
        store.add_documents(chunks)

        mock_collection.insert_many.assert_called_once()
        inserted = mock_collection.insert_many.call_args[0][0]
        assert len(inserted) == 3
        for i, doc in enumerate(inserted):
            assert doc["text"] == f"doc{i}"
            assert doc["source_filename"] == f"file{i}.pdf"
            assert doc["page_number"] == i

    def test_add_empty_list_is_noop(self, store: MongoAtlasVectorStore, mock_collection: MagicMock):
        store.add_documents([])
        mock_collection.insert_many.assert_not_called()

    def test_dimension_mismatch_raises(self, store: MongoAtlasVectorStore):
        bad_chunk = DocumentChunk(
            text="bad",
            embedding=[1.0, 2.0],  # wrong dim
            metadata=ChunkMetadata(source_filename="x.pdf", page_number=1),
        )
        with pytest.raises(ValueError, match="dimension mismatch"):
            store.add_documents([bad_chunk])


# ---------------------------------------------------------------------------
# similarity_search
# ---------------------------------------------------------------------------


class TestSimilaritySearch:
    def test_empty_collection_returns_empty(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        mock_collection.count_documents.return_value = 0
        results = store.similarity_search(_query_embedding(), k=5)
        assert results == []

    def test_returns_results_from_aggregation(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        mock_collection.count_documents.return_value = 3
        mock_collection.aggregate.return_value = [
            {"text": "chunk1", "source_filename": "a.pdf", "page_number": 1, "score": 0.95},
            {"text": "chunk2", "source_filename": "b.pdf", "page_number": 2, "score": 0.80},
        ]

        results = store.similarity_search(_query_embedding(), k=5)

        assert len(results) == 2
        assert results[0].text == "chunk1"
        assert results[0].metadata.source_filename == "a.pdf"
        assert results[0].metadata.page_number == 1
        assert results[0].score == 0.95
        assert results[1].text == "chunk2"
        assert results[1].score == 0.80

    def test_aggregation_pipeline_structure(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        mock_collection.count_documents.return_value = 1
        mock_collection.aggregate.return_value = []
        query_vec = [1.0] * EMBED_DIM
        query_str = json.dumps(query_vec)

        store.similarity_search(query_str, k=3)

        mock_collection.aggregate.assert_called_once()
        pipeline = mock_collection.aggregate.call_args[0][0]

        # First stage must be $vectorSearch
        assert "$vectorSearch" in pipeline[0]
        vs = pipeline[0]["$vectorSearch"]
        assert vs["index"] == "test_vector_index"
        assert vs["path"] == "embedding"
        assert vs["queryVector"] == query_vec
        assert vs["limit"] == 3
        assert vs["numCandidates"] >= 30  # at least k * 10

    def test_search_with_k_1(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        mock_collection.count_documents.return_value = 10
        mock_collection.aggregate.return_value = [
            {"text": "best", "source_filename": "top.pdf", "page_number": 5, "score": 0.99},
        ]

        results = store.similarity_search(_query_embedding(), k=1)
        assert len(results) == 1
        assert results[0].text == "best"


# ---------------------------------------------------------------------------
# delete_by_source
# ---------------------------------------------------------------------------


class TestDeleteBySource:
    def test_delete_returns_count(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        mock_result = MagicMock()
        mock_result.deleted_count = 5
        mock_collection.delete_many.return_value = mock_result

        deleted = store.delete_by_source("old.pdf")

        assert deleted == 5
        mock_collection.delete_many.assert_called_once_with(
            {"source_filename": "old.pdf"}
        )

    def test_delete_nonexistent_returns_zero(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        mock_result = MagicMock()
        mock_result.deleted_count = 0
        mock_collection.delete_many.return_value = mock_result

        deleted = store.delete_by_source("nope.pdf")
        assert deleted == 0


# ---------------------------------------------------------------------------
# list_sources
# ---------------------------------------------------------------------------


class TestListSources:
    def test_empty_collection(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        mock_collection.aggregate.return_value = []
        sources = store.list_sources()
        assert sources == []

    def test_returns_grouped_sources(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        now = datetime.now(timezone.utc)
        mock_collection.aggregate.return_value = [
            {"_id": "a.pdf", "chunk_count": 3, "earliest": now},
            {"_id": "b.pdf", "chunk_count": 1, "earliest": now},
        ]

        sources = store.list_sources()

        assert len(sources) == 2
        filenames = {s.filename for s in sources}
        assert filenames == {"a.pdf", "b.pdf"}

        a_info = next(s for s in sources if s.filename == "a.pdf")
        assert a_info.chunk_count == 3
        assert a_info.status == "completed"
        assert a_info.document_id  # non-empty

    def test_list_sources_aggregation_pipeline(
        self, store: MongoAtlasVectorStore, mock_collection: MagicMock
    ):
        mock_collection.aggregate.return_value = []
        store.list_sources()

        mock_collection.aggregate.assert_called_once()
        pipeline = mock_collection.aggregate.call_args[0][0]

        # First stage: $group by source_filename
        assert "$group" in pipeline[0]
        group = pipeline[0]["$group"]
        assert group["_id"] == "$source_filename"
        assert "chunk_count" in group
        assert "earliest" in group
