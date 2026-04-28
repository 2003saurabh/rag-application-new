"""Unit tests for the vector store abstraction and FAISS backend."""

import json
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

from app.models.schemas import ChunkMetadata, DocumentChunk
from app.services.vector_store import FAISSVectorStore, VectorStoreBase


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

EMBED_DIM = 8  # small dimension for fast tests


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
    """Return a JSON-encoded embedding suitable for similarity_search."""
    if vec is None:
        vec = np.random.default_rng().standard_normal(EMBED_DIM).tolist()
    return json.dumps(vec)


@pytest.fixture()
def tmp_index_dir(tmp_path: Path) -> Path:
    """Provide a temporary directory for the FAISS index."""
    return tmp_path / "faiss_index"


@pytest.fixture()
def store(tmp_index_dir: Path) -> FAISSVectorStore:
    return FAISSVectorStore(str(tmp_index_dir), embedding_dim=EMBED_DIM)


# ---------------------------------------------------------------------------
# ABC contract
# ---------------------------------------------------------------------------


class TestVectorStoreBase:
    def test_is_abstract(self):
        assert issubclass(VectorStoreBase, type) is False
        with pytest.raises(TypeError):
            VectorStoreBase()  # type: ignore[abstract]

    def test_faiss_is_subclass(self):
        assert issubclass(FAISSVectorStore, VectorStoreBase)



# ---------------------------------------------------------------------------
# add_documents
# ---------------------------------------------------------------------------


class TestAddDocuments:
    def test_add_single_chunk(self, store: FAISSVectorStore):
        chunk = _make_chunk("hello world")
        store.add_documents([chunk])
        sources = store.list_sources()
        assert len(sources) == 1
        assert sources[0].chunk_count == 1

    def test_add_empty_list_is_noop(self, store: FAISSVectorStore):
        store.add_documents([])
        assert store.list_sources() == []

    def test_additive_indexing_preserves_existing(self, store: FAISSVectorStore):
        """Req 7.7 – new docs merge without removing existing."""
        chunks_a = [_make_chunk(f"a{i}", source="a.pdf") for i in range(3)]
        store.add_documents(chunks_a)

        chunks_b = [_make_chunk(f"b{i}", source="b.pdf") for i in range(2)]
        store.add_documents(chunks_b)

        sources = {s.filename: s.chunk_count for s in store.list_sources()}
        assert sources["a.pdf"] == 3
        assert sources["b.pdf"] == 2

    def test_dimension_mismatch_raises(self, store: FAISSVectorStore):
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
    def test_empty_index_returns_empty(self, store: FAISSVectorStore):
        results = store.similarity_search(_query_embedding(), k=5)
        assert results == []

    def test_returns_at_most_k_results(self, store: FAISSVectorStore):
        chunks = [_make_chunk(f"doc{i}") for i in range(10)]
        store.add_documents(chunks)

        results = store.similarity_search(_query_embedding(), k=3)
        assert len(results) <= 3

    def test_results_ranked_by_descending_score(self, store: FAISSVectorStore):
        """Req 7.5 – results ordered by descending cosine similarity."""
        chunks = [_make_chunk(f"doc{i}") for i in range(5)]
        store.add_documents(chunks)

        results = store.similarity_search(_query_embedding(), k=5)
        scores = [r.score for r in results]
        assert scores == sorted(scores, reverse=True)

    def test_search_returns_correct_metadata(self, store: FAISSVectorStore):
        chunk = _make_chunk("important text", source="report.pdf", page=42)
        store.add_documents([chunk])

        results = store.similarity_search(
            json.dumps(chunk.embedding), k=1
        )
        assert len(results) == 1
        assert results[0].text == "important text"
        assert results[0].metadata.source_filename == "report.pdf"
        assert results[0].metadata.page_number == 42

    def test_k_larger_than_index_returns_all(self, store: FAISSVectorStore):
        chunks = [_make_chunk(f"doc{i}") for i in range(3)]
        store.add_documents(chunks)

        results = store.similarity_search(_query_embedding(), k=100)
        assert len(results) == 3


# ---------------------------------------------------------------------------
# delete_by_source
# ---------------------------------------------------------------------------


class TestDeleteBySource:
    def test_delete_removes_all_chunks_for_source(self, store: FAISSVectorStore):
        """Req 7.8 – delete removes all embeddings for a source."""
        store.add_documents([_make_chunk(f"a{i}", source="a.pdf") for i in range(3)])
        store.add_documents([_make_chunk(f"b{i}", source="b.pdf") for i in range(2)])

        deleted = store.delete_by_source("a.pdf")
        assert deleted == 3

        sources = {s.filename for s in store.list_sources()}
        assert "a.pdf" not in sources
        assert "b.pdf" in sources

    def test_delete_nonexistent_source_returns_zero(self, store: FAISSVectorStore):
        deleted = store.delete_by_source("nope.pdf")
        assert deleted == 0

    def test_deleted_docs_not_in_search(self, store: FAISSVectorStore):
        vec = np.ones(EMBED_DIM, dtype=np.float32).tolist()
        store.add_documents([_make_chunk("target", source="gone.pdf", embedding=vec)])
        store.add_documents([_make_chunk("keeper", source="stay.pdf")])

        store.delete_by_source("gone.pdf")

        results = store.similarity_search(json.dumps(vec), k=10)
        filenames = {r.metadata.source_filename for r in results}
        assert "gone.pdf" not in filenames


# ---------------------------------------------------------------------------
# list_sources
# ---------------------------------------------------------------------------


class TestListSources:
    def test_empty_store(self, store: FAISSVectorStore):
        assert store.list_sources() == []

    def test_groups_by_filename(self, store: FAISSVectorStore):
        store.add_documents([
            _make_chunk("a1", source="a.pdf"),
            _make_chunk("a2", source="a.pdf"),
            _make_chunk("b1", source="b.pdf"),
        ])
        sources = {s.filename: s.chunk_count for s in store.list_sources()}
        assert sources == {"a.pdf": 2, "b.pdf": 1}

    def test_document_info_fields(self, store: FAISSVectorStore):
        store.add_documents([_make_chunk("x", source="x.pdf")])
        info = store.list_sources()[0]
        assert info.document_id  # non-empty
        assert info.filename == "x.pdf"
        assert info.status == "completed"
        assert info.uploaded_at is not None


# ---------------------------------------------------------------------------
# Persistence (save / load)
# ---------------------------------------------------------------------------


class TestPersistence:
    def test_data_survives_reload(self, tmp_index_dir: Path):
        """Req 7.6 – data persists across restarts."""
        store1 = FAISSVectorStore(str(tmp_index_dir), embedding_dim=EMBED_DIM)
        chunks = [_make_chunk(f"doc{i}", source="persist.pdf") for i in range(4)]
        store1.add_documents(chunks)

        # Create a brand-new instance pointing at the same path
        store2 = FAISSVectorStore(str(tmp_index_dir), embedding_dim=EMBED_DIM)
        sources = store2.list_sources()
        assert len(sources) == 1
        assert sources[0].chunk_count == 4

    def test_search_works_after_reload(self, tmp_index_dir: Path):
        store1 = FAISSVectorStore(str(tmp_index_dir), embedding_dim=EMBED_DIM)
        vec = np.ones(EMBED_DIM, dtype=np.float32).tolist()
        store1.add_documents([_make_chunk("findme", embedding=vec)])

        store2 = FAISSVectorStore(str(tmp_index_dir), embedding_dim=EMBED_DIM)
        results = store2.similarity_search(json.dumps(vec), k=1)
        assert len(results) == 1
        assert results[0].text == "findme"

    def test_additive_after_reload(self, tmp_index_dir: Path):
        """Req 7.7 – additive indexing works across restarts."""
        store1 = FAISSVectorStore(str(tmp_index_dir), embedding_dim=EMBED_DIM)
        store1.add_documents([_make_chunk("first", source="first.pdf")])

        store2 = FAISSVectorStore(str(tmp_index_dir), embedding_dim=EMBED_DIM)
        store2.add_documents([_make_chunk("second", source="second.pdf")])

        sources = {s.filename for s in store2.list_sources()}
        assert sources == {"first.pdf", "second.pdf"}


# ---------------------------------------------------------------------------
# create_vector_store factory
# ---------------------------------------------------------------------------


class TestCreateVectorStore:
    """Tests for the create_vector_store() factory function."""

    def test_faiss_backend(self, tmp_path, monkeypatch):
        """Factory returns FAISSVectorStore when backend is 'faiss'."""
        monkeypatch.setattr(
            "app.services.vector_store.settings",
            type("S", (), {
                "VECTOR_STORE_BACKEND": "faiss",
                "FAISS_INDEX_PATH": str(tmp_path / "idx"),
            })(),
        )
        from app.services.vector_store import create_vector_store

        store = create_vector_store()
        assert isinstance(store, FAISSVectorStore)

    def test_mongo_atlas_backend(self, monkeypatch):
        """Factory returns MongoAtlasVectorStore when backend is 'mongo_atlas'."""
        from unittest.mock import MagicMock
        from app.services.vector_store import MongoAtlasVectorStore

        fake_db = MagicMock()
        fake_mongodb = MagicMock()
        fake_mongodb.db.__getitem__ = MagicMock(return_value=fake_db)

        monkeypatch.setattr(
            "app.services.vector_store.settings",
            type("S", (), {
                "VECTOR_STORE_BACKEND": "mongo_atlas",
            })(),
        )
        monkeypatch.setattr(
            "app.core.database.mongodb", fake_mongodb,
        )

        from app.services.vector_store import create_vector_store

        store = create_vector_store()
        assert isinstance(store, MongoAtlasVectorStore)
        fake_mongodb.db.__getitem__.assert_called_with("vector_embeddings")

    def test_unknown_backend_raises_value_error(self, monkeypatch):
        """Factory raises ValueError for unrecognised backend values."""
        monkeypatch.setattr(
            "app.services.vector_store.settings",
            type("S", (), {
                "VECTOR_STORE_BACKEND": "unknown_backend",
            })(),
        )
        from app.services.vector_store import create_vector_store

        with pytest.raises(ValueError, match="Unknown VECTOR_STORE_BACKEND"):
            create_vector_store()
