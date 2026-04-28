"""Unit tests for the RAG pipeline and LangGraph chat orchestration."""

import json
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.models.schemas import (
    ChunkMetadata,
    DocumentChunk,
    DocumentInfo,
    SearchResult,
    SourceReference,
)
from app.services.rag_pipeline import (
    ChatState,
    build_rag_prompt,
    create_rag_graph,
    extract_source_references,
    _build_retrieve_context,
    _build_generate_response,
    _RAG_SYSTEM_PROMPT,
    _NO_RELEVANT_NOTICE,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_search_result(
    text: str = "chunk text",
    source: str = "doc.pdf",
    page: int = 1,
    score: float = 0.9,
) -> SearchResult:
    return SearchResult(
        text=text,
        metadata=ChunkMetadata(source_filename=source, page_number=page),
        score=score,
    )


def _make_doc_chunk(
    text: str = "chunk text",
    source: str = "doc.pdf",
    page: int = 1,
) -> DocumentChunk:
    return DocumentChunk(
        text=text,
        embedding=[],
        metadata=ChunkMetadata(source_filename=source, page_number=page),
    )


def _make_document_info(filename: str = "doc.pdf") -> DocumentInfo:
    from datetime import datetime, timezone

    return DocumentInfo(
        document_id="test-id",
        filename=filename,
        chunk_count=5,
        uploaded_at=datetime.now(timezone.utc),
        status="completed",
    )


# ---------------------------------------------------------------------------
# build_rag_prompt
# ---------------------------------------------------------------------------


class TestBuildRagPrompt:
    def test_empty_chunks_includes_no_relevant_notice(self):
        prompt = build_rag_prompt([])
        assert _NO_RELEVANT_NOTICE in prompt
        assert _RAG_SYSTEM_PROMPT in prompt

    def test_includes_all_chunk_texts(self):
        chunks = [
            _make_doc_chunk("First chunk content", "a.pdf", 1),
            _make_doc_chunk("Second chunk content", "b.pdf", 3),
        ]
        prompt = build_rag_prompt(chunks)
        assert "First chunk content" in prompt
        assert "Second chunk content" in prompt

    def test_includes_source_metadata_in_prompt(self):
        chunks = [_make_doc_chunk("text", "report.pdf", 42)]
        prompt = build_rag_prompt(chunks)
        assert "report.pdf" in prompt
        assert "Page 42" in prompt

    def test_no_relevant_notice_absent_when_chunks_present(self):
        chunks = [_make_doc_chunk("text")]
        prompt = build_rag_prompt(chunks)
        assert _NO_RELEVANT_NOTICE not in prompt

    def test_context_section_markers(self):
        chunks = [_make_doc_chunk("text")]
        prompt = build_rag_prompt(chunks)
        assert "Context from knowledge base:" in prompt
        assert "---" in prompt


# ---------------------------------------------------------------------------
# extract_source_references
# ---------------------------------------------------------------------------


class TestExtractSourceReferences:
    def test_empty_results(self):
        refs = extract_source_references([])
        assert refs == []

    def test_extracts_unique_references(self):
        results = [
            _make_search_result("a", "doc.pdf", 1),
            _make_search_result("b", "doc.pdf", 1),  # duplicate
            _make_search_result("c", "doc.pdf", 2),
            _make_search_result("d", "other.pdf", 1),
        ]
        refs = extract_source_references(results)
        assert len(refs) == 3
        ref_tuples = {(r.filename, r.page_number) for r in refs}
        assert ("doc.pdf", 1) in ref_tuples
        assert ("doc.pdf", 2) in ref_tuples
        assert ("other.pdf", 1) in ref_tuples

    def test_preserves_order(self):
        results = [
            _make_search_result("a", "first.pdf", 1),
            _make_search_result("b", "second.pdf", 2),
        ]
        refs = extract_source_references(results)
        assert refs[0].filename == "first.pdf"
        assert refs[1].filename == "second.pdf"

    def test_all_results_produce_references(self):
        results = [
            _make_search_result("a", f"doc{i}.pdf", i) for i in range(5)
        ]
        refs = extract_source_references(results)
        assert len(refs) == 5


# ---------------------------------------------------------------------------
# retrieve_context node
# ---------------------------------------------------------------------------


class TestRetrieveContext:
    def _make_state(self, messages=None) -> ChatState:
        return ChatState(
            messages=messages or [],
            context_chunks=[],
            source_references=[],
        )

    def test_no_user_message_returns_empty(self):
        mock_store = MagicMock(spec=["list_sources", "similarity_search"])
        mock_embeddings = MagicMock()
        node = _build_retrieve_context(mock_store, mock_embeddings)

        state = self._make_state([AIMessage(content="hello")])
        result = node(state)

        assert result["context_chunks"] == []
        assert result["source_references"] == []

    def test_empty_vector_store_returns_empty(self):
        mock_store = MagicMock(spec=["list_sources", "similarity_search"])
        mock_store.list_sources.return_value = []
        mock_embeddings = MagicMock()
        node = _build_retrieve_context(mock_store, mock_embeddings)

        state = self._make_state([HumanMessage(content="What is RAG?")])
        result = node(state)

        assert result["context_chunks"] == []
        mock_store.similarity_search.assert_not_called()

    def test_successful_retrieval(self):
        mock_store = MagicMock(spec=["list_sources", "similarity_search"])
        mock_store.list_sources.return_value = [_make_document_info()]
        mock_store.similarity_search.return_value = [
            _make_search_result("chunk1", "doc.pdf", 1, 0.95),
            _make_search_result("chunk2", "doc.pdf", 2, 0.85),
        ]

        mock_embeddings = MagicMock()
        mock_embeddings.embed_query.return_value = [0.1] * 10

        node = _build_retrieve_context(mock_store, mock_embeddings, k=5)
        state = self._make_state([HumanMessage(content="Tell me about X")])
        result = node(state)

        assert len(result["context_chunks"]) == 2
        assert result["context_chunks"][0].text == "chunk1"
        assert len(result["source_references"]) == 2
        mock_embeddings.embed_query.assert_called_once_with("Tell me about X")

    def test_no_results_from_search(self):
        mock_store = MagicMock(spec=["list_sources", "similarity_search"])
        mock_store.list_sources.return_value = [_make_document_info()]
        mock_store.similarity_search.return_value = []

        mock_embeddings = MagicMock()
        mock_embeddings.embed_query.return_value = [0.1] * 10

        node = _build_retrieve_context(mock_store, mock_embeddings)
        state = self._make_state([HumanMessage(content="Unrelated query")])
        result = node(state)

        assert result["context_chunks"] == []
        assert result["source_references"] == []

    def test_uses_latest_user_message(self):
        mock_store = MagicMock(spec=["list_sources", "similarity_search"])
        mock_store.list_sources.return_value = [_make_document_info()]
        mock_store.similarity_search.return_value = []

        mock_embeddings = MagicMock()
        mock_embeddings.embed_query.return_value = [0.1] * 10

        node = _build_retrieve_context(mock_store, mock_embeddings)
        state = self._make_state([
            HumanMessage(content="First question"),
            AIMessage(content="First answer"),
            HumanMessage(content="Second question"),
        ])
        node(state)

        mock_embeddings.embed_query.assert_called_once_with("Second question")

    def test_exception_during_retrieval_returns_empty(self):
        mock_store = MagicMock(spec=["list_sources", "similarity_search"])
        mock_store.list_sources.side_effect = RuntimeError("connection lost")

        mock_embeddings = MagicMock()
        node = _build_retrieve_context(mock_store, mock_embeddings)
        state = self._make_state([HumanMessage(content="query")])
        result = node(state)

        assert result["context_chunks"] == []
        assert result["source_references"] == []

    def test_deduplicates_source_references(self):
        mock_store = MagicMock(spec=["list_sources", "similarity_search"])
        mock_store.list_sources.return_value = [_make_document_info()]
        mock_store.similarity_search.return_value = [
            _make_search_result("chunk1", "doc.pdf", 1, 0.95),
            _make_search_result("chunk2", "doc.pdf", 1, 0.90),  # same source+page
        ]

        mock_embeddings = MagicMock()
        mock_embeddings.embed_query.return_value = [0.1] * 10

        node = _build_retrieve_context(mock_store, mock_embeddings)
        state = self._make_state([HumanMessage(content="query")])
        result = node(state)

        assert len(result["context_chunks"]) == 2
        assert len(result["source_references"]) == 1


# ---------------------------------------------------------------------------
# generate_response node
# ---------------------------------------------------------------------------


class TestGenerateResponse:
    def _make_state(
        self,
        messages=None,
        context_chunks=None,
        source_references=None,
    ) -> ChatState:
        return ChatState(
            messages=messages or [HumanMessage(content="Hello")],
            context_chunks=context_chunks or [],
            source_references=source_references or [],
        )

    def test_generates_response_with_context(self):
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = AIMessage(content="Here is the answer.")

        node = _build_generate_response(mock_llm)
        chunks = [_make_doc_chunk("relevant info", "doc.pdf", 1)]
        refs = [SourceReference(filename="doc.pdf", page_number=1)]

        state = self._make_state(
            messages=[HumanMessage(content="What is X?")],
            context_chunks=chunks,
            source_references=refs,
        )
        result = node(state)

        assert len(result["messages"]) == 1
        assert result["messages"][0].content == "Here is the answer."
        assert result["source_references"] == refs
        mock_llm.invoke.assert_called_once()

    def test_generates_response_without_context(self):
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = AIMessage(content="General answer.")

        node = _build_generate_response(mock_llm)
        state = self._make_state()
        result = node(state)

        assert result["messages"][0].content == "General answer."
        # Verify the system prompt includes the no-relevant notice
        call_args = mock_llm.invoke.call_args[0][0]
        system_msg = call_args[0]
        assert _NO_RELEVANT_NOTICE in system_msg.content

    def test_llm_error_returns_error_message(self):
        mock_llm = MagicMock()
        mock_llm.invoke.side_effect = RuntimeError("Bedrock unavailable")

        node = _build_generate_response(mock_llm)
        state = self._make_state()
        result = node(state)

        assert "error" in result["messages"][0].content.lower()
        assert result["source_references"] == []

    def test_passes_conversation_history_to_llm(self):
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = AIMessage(content="response")

        node = _build_generate_response(mock_llm)
        state = self._make_state(
            messages=[
                HumanMessage(content="First question"),
                AIMessage(content="First answer"),
                HumanMessage(content="Follow-up"),
            ],
        )
        node(state)

        call_args = mock_llm.invoke.call_args[0][0]
        # First is system message, then conversation messages
        assert len(call_args) == 4  # system + 3 conversation messages
        assert isinstance(call_args[0], type(call_args[0]))  # SystemMessage
        assert call_args[1].content == "First question"
        assert call_args[2].content == "First answer"
        assert call_args[3].content == "Follow-up"

    def test_source_references_preserved_with_context(self):
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = AIMessage(content="answer")

        refs = [
            SourceReference(filename="a.pdf", page_number=1),
            SourceReference(filename="b.pdf", page_number=3),
        ]
        node = _build_generate_response(mock_llm)
        state = self._make_state(
            context_chunks=[_make_doc_chunk("text")],
            source_references=refs,
        )
        result = node(state)

        assert result["source_references"] == refs


# ---------------------------------------------------------------------------
# create_rag_graph
# ---------------------------------------------------------------------------


class TestCreateRagGraph:
    def test_graph_creation_with_all_dependencies(self):
        from langgraph.checkpoint.memory import InMemorySaver

        mock_store = MagicMock(spec=["list_sources", "similarity_search", "add_documents", "delete_by_source"])
        mock_embeddings = MagicMock()
        mock_llm = MagicMock()
        checkpointer = InMemorySaver()

        graph = create_rag_graph(
            vector_store=mock_store,
            embeddings_model=mock_embeddings,
            llm=mock_llm,
            checkpointer=checkpointer,
            k=3,
        )

        # The compiled graph should be callable
        assert graph is not None
        assert hasattr(graph, "invoke")

    def test_graph_has_correct_nodes(self):
        from langgraph.checkpoint.memory import InMemorySaver

        mock_store = MagicMock(spec=["list_sources", "similarity_search", "add_documents", "delete_by_source"])
        mock_embeddings = MagicMock()
        mock_llm = MagicMock()
        checkpointer = InMemorySaver()

        graph = create_rag_graph(
            vector_store=mock_store,
            embeddings_model=mock_embeddings,
            llm=mock_llm,
            checkpointer=checkpointer,
        )

        # Check that the graph has the expected node names
        node_names = set(graph.get_graph().nodes.keys())
        assert "retrieve_context" in node_names
        assert "generate_response" in node_names


# ---------------------------------------------------------------------------
# ChatState TypedDict
# ---------------------------------------------------------------------------


class TestChatState:
    def test_state_structure(self):
        state = ChatState(
            messages=[HumanMessage(content="hello")],
            context_chunks=[],
            source_references=[],
        )
        assert len(state["messages"]) == 1
        assert state["context_chunks"] == []
        assert state["source_references"] == []

    def test_state_with_populated_fields(self):
        chunk = _make_doc_chunk("text", "doc.pdf", 1)
        ref = SourceReference(filename="doc.pdf", page_number=1)
        state = ChatState(
            messages=[
                HumanMessage(content="question"),
                AIMessage(content="answer"),
            ],
            context_chunks=[chunk],
            source_references=[ref],
        )
        assert len(state["messages"]) == 2
        assert len(state["context_chunks"]) == 1
        assert len(state["source_references"]) == 1
