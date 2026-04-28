"""LangGraph-based RAG pipeline with vector store retrieval and Bedrock LLM generation.

Defines a two-node StateGraph:
  START → retrieve_context → generate_response → END

The pipeline:
1. Takes the latest user message
2. Generates an embedding and searches the vector store for relevant chunks
3. Builds a RAG prompt with context chunks + conversation history
4. Invokes Bedrock Claude 3 Sonnet
5. Extracts source references from retrieved chunks
6. Returns the response with source references
"""

import json
import logging
from typing import Annotated, Any

from langchain_aws import BedrockEmbeddings, ChatBedrock
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.mongodb import MongoDBSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

from app.core.config import settings
from app.models.schemas import (
    ChunkMetadata,
    DocumentChunk,
    SearchResult,
    SourceReference,
)
from app.services.vector_store import VectorStoreBase

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class ChatState(TypedDict):
    """State flowing through the LangGraph chat graph."""

    messages: Annotated[list[BaseMessage], add_messages]
    context_chunks: list[DocumentChunk]
    source_references: list[SourceReference]


# ---------------------------------------------------------------------------
# RAG system prompt
# ---------------------------------------------------------------------------

_RAG_SYSTEM_PROMPT = (
    "You are a helpful assistant that answers questions based on the provided "
    "document context. Use the context below to answer the user's question. "
    "If the context is relevant, ground your answer in it and cite the source "
    "documents. If the context is not relevant or empty, use your general "
    "knowledge to answer but let the user know that no relevant documents "
    "were found in the knowledge base.\n\n"
)

_NO_DOCS_NOTICE = (
    "Note: No documents are currently indexed in the knowledge base. "
    "Responding with general knowledge."
)

_NO_RELEVANT_NOTICE = (
    "Note: No relevant documents were found in the knowledge base for this query. "
    "Responding with general knowledge."
)


# ---------------------------------------------------------------------------
# Node functions
# ---------------------------------------------------------------------------

def _build_retrieve_context(
    vector_store: VectorStoreBase,
    embeddings_model: BedrockEmbeddings,
    k: int = 5,
):
    """Return a retrieve_context node function closed over the vector store and embeddings."""

    def retrieve_context(state: ChatState) -> dict[str, Any]:
        """Query vector store with the latest user message. Populate context_chunks."""
        messages = state["messages"]

        # Find the latest human message
        latest_user_msg = ""
        for msg in reversed(messages):
            if isinstance(msg, HumanMessage):
                latest_user_msg = msg.content
                break

        if not latest_user_msg:
            logger.warning("No user message found in state for retrieval")
            return {"context_chunks": [], "source_references": []}

        try:
            # Check if vector store has any documents
            sources = vector_store.list_sources()
            if not sources:
                logger.info("Vector store is empty — skipping retrieval")
                return {"context_chunks": [], "source_references": []}

            # Generate embedding for the query
            query_embedding = embeddings_model.embed_query(latest_user_msg)
            query_json = json.dumps(query_embedding)

            # Search the vector store
            results: list[SearchResult] = vector_store.similarity_search(
                query_json, k=k
            )

            if not results:
                logger.info("No relevant chunks found for query")
                return {"context_chunks": [], "source_references": []}

            # Convert SearchResults to DocumentChunks (without embeddings for state)
            context_chunks = [
                DocumentChunk(
                    text=r.text,
                    embedding=[],  # no need to carry embeddings in state
                    metadata=r.metadata,
                )
                for r in results
            ]

            # Extract unique source references
            seen = set()
            source_refs: list[SourceReference] = []
            for r in results:
                key = (r.metadata.source_filename, r.metadata.page_number)
                if key not in seen:
                    seen.add(key)
                    source_refs.append(
                        SourceReference(
                            filename=r.metadata.source_filename,
                            page_number=r.metadata.page_number,
                        )
                    )

            logger.info(
                "Retrieved %d chunks from %d sources",
                len(context_chunks),
                len(source_refs),
            )
            return {
                "context_chunks": context_chunks,
                "source_references": source_refs,
            }

        except Exception:
            logger.exception("Error during context retrieval")
            return {"context_chunks": [], "source_references": []}

    return retrieve_context


def _build_generate_response(llm: ChatBedrock):
    """Return a generate_response node function closed over the LLM."""

    def generate_response(state: ChatState) -> dict[str, Any]:
        """Build RAG prompt from context_chunks + messages. Invoke Bedrock Claude 3 Sonnet."""
        context_chunks: list[DocumentChunk] = state.get("context_chunks", [])
        source_references: list[SourceReference] = state.get("source_references", [])

        # Build the system prompt with context
        system_text = _RAG_SYSTEM_PROMPT

        if not context_chunks:
            # Check if this is because the store is empty or no relevant docs
            system_text += _NO_RELEVANT_NOTICE
        else:
            system_text += "Context from knowledge base:\n"
            system_text += "---\n"
            for i, chunk in enumerate(context_chunks, 1):
                system_text += (
                    f"[Source: {chunk.metadata.source_filename}, "
                    f"Page {chunk.metadata.page_number}]\n"
                    f"{chunk.text}\n\n"
                )
            system_text += "---\n"

        # Build message list for the LLM
        llm_messages: list[BaseMessage] = [SystemMessage(content=system_text)]

        # Add conversation history (excluding system messages already in state)
        for msg in state["messages"]:
            if isinstance(msg, (HumanMessage, AIMessage)):
                llm_messages.append(msg)

        try:
            response = llm.invoke(llm_messages)
            logger.info("Generated response with %d source references", len(source_references))

            return {
                "messages": [response],
                "source_references": source_references,
            }

        except Exception:
            logger.exception("Error invoking Bedrock LLM")
            error_msg = AIMessage(
                content="I'm sorry, I encountered an error generating a response. Please try again."
            )
            return {
                "messages": [error_msg],
                "source_references": [],
            }

    return generate_response


# ---------------------------------------------------------------------------
# Graph builder
# ---------------------------------------------------------------------------

def build_rag_prompt(context_chunks: list[DocumentChunk]) -> str:
    """Build the RAG system prompt string from context chunks.

    Exposed as a standalone function for testability (Property 12).
    """
    system_text = _RAG_SYSTEM_PROMPT

    if not context_chunks:
        system_text += _NO_RELEVANT_NOTICE
    else:
        system_text += "Context from knowledge base:\n"
        system_text += "---\n"
        for chunk in context_chunks:
            system_text += (
                f"[Source: {chunk.metadata.source_filename}, "
                f"Page {chunk.metadata.page_number}]\n"
                f"{chunk.text}\n\n"
            )
        system_text += "---\n"

    return system_text


def extract_source_references(
    results: list[SearchResult],
) -> list[SourceReference]:
    """Extract unique source references from search results.

    Exposed as a standalone function for testability (Property 12).
    """
    seen: set[tuple[str, int]] = set()
    refs: list[SourceReference] = []
    for r in results:
        key = (r.metadata.source_filename, r.metadata.page_number)
        if key not in seen:
            seen.add(key)
            refs.append(
                SourceReference(
                    filename=r.metadata.source_filename,
                    page_number=r.metadata.page_number,
                )
            )
    return refs


def create_rag_graph(
    vector_store: VectorStoreBase,
    embeddings_model: BedrockEmbeddings | None = None,
    llm: ChatBedrock | None = None,
    checkpointer: MongoDBSaver | None = None,
    k: int = 5,
):
    """Build and compile the LangGraph RAG chat graph.

    Parameters
    ----------
    vector_store:
        The vector store backend to query for relevant chunks.
    embeddings_model:
        BedrockEmbeddings instance for query embedding generation.
        If None, creates one from settings.
    llm:
        ChatBedrock instance for response generation.
        If None, creates one from settings.
    checkpointer:
        MongoDBSaver checkpointer for conversation state persistence.
        If None, creates one from settings.MONGODB_URI.
    k:
        Number of top-k chunks to retrieve from the vector store.

    Returns
    -------
    Compiled LangGraph graph ready for invocation.
    """
    if embeddings_model is None:
        embeddings_model = BedrockEmbeddings(
            model_id=settings.BEDROCK_EMBED_MODEL_ID,
            region_name=settings.AWS_REGION,
        )

    if llm is None:
        llm = ChatBedrock(
            model_id=settings.BEDROCK_CHAT_MODEL_ID,
            region_name=settings.AWS_REGION,
            streaming=True,
        )

    if checkpointer is None:
        checkpointer = MongoDBSaver.from_conn_string(
            settings.MONGODB_URI,
            db_name=settings.MONGODB_DB_NAME,
        )

    # Build node functions
    retrieve_node = _build_retrieve_context(vector_store, embeddings_model, k=k)
    generate_node = _build_generate_response(llm)

    # Construct the graph
    graph = StateGraph(ChatState)
    graph.add_node("retrieve_context", retrieve_node)
    graph.add_node("generate_response", generate_node)

    graph.add_edge(START, "retrieve_context")
    graph.add_edge("retrieve_context", "generate_response")
    graph.add_edge("generate_response", END)

    return graph.compile(checkpointer=checkpointer)
