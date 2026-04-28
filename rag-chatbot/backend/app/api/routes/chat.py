"""Chat and conversation management endpoints."""

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.api.dependencies import get_current_user
from app.models.schemas import (
    ChatMessageRequest,
    ConversationHistory,
    ConversationSummary,
)
from app.services.auth import TokenClaims
from app.services.session_store import SessionStore
from app.services.sse_formatter import format_done_event, format_sources_event, format_token_event

logger = logging.getLogger(__name__)

router = APIRouter(tags=["chat"])

_session_store = SessionStore()


def _get_session_store() -> SessionStore:
    """Return the module-level SessionStore instance (overridable in tests)."""
    return _session_store


@router.get("/api/conversations", response_model=list[ConversationSummary])
async def list_conversations(
    claims: TokenClaims = Depends(get_current_user),
    store: SessionStore = Depends(_get_session_store),
) -> list[ConversationSummary]:
    """List all conversations for the authenticated user."""
    return store.list_conversations(claims.user_id)


@router.post(
    "/api/conversations",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    claims: TokenClaims = Depends(get_current_user),
    store: SessionStore = Depends(_get_session_store),
) -> ConversationSummary:
    """Create a new conversation for the authenticated user."""
    return store.create_conversation(claims.user_id)


@router.get(
    "/api/conversations/{conversation_id}",
    response_model=ConversationHistory,
)
async def get_conversation_history(
    conversation_id: str,
    claims: TokenClaims = Depends(get_current_user),
    store: SessionStore = Depends(_get_session_store),
) -> ConversationHistory:
    """Return the full message history for a conversation.

    Verifies the conversation belongs to the authenticated user before
    returning data.
    """
    # Verify ownership
    conversations = store.list_conversations(claims.user_id)
    if not any(c.conversation_id == conversation_id for c in conversations):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )
    return store.get_conversation_history(conversation_id)


@router.delete(
    "/api/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_conversation(
    conversation_id: str,
    claims: TokenClaims = Depends(get_current_user),
    store: SessionStore = Depends(_get_session_store),
) -> None:
    """Delete a conversation and all its messages.

    Verifies the conversation belongs to the authenticated user.
    """
    conversations = store.list_conversations(claims.user_id)
    if not any(c.conversation_id == conversation_id for c in conversations):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )
    store.delete_conversation(conversation_id)


@router.post("/api/chat/{conversation_id}")
async def send_message(
    conversation_id: str,
    body: ChatMessageRequest,
    claims: TokenClaims = Depends(get_current_user),
    store: SessionStore = Depends(_get_session_store),
) -> StreamingResponse:
    """Send a chat message and receive an SSE-streamed response.

    1. Verify conversation ownership
    2. Save the user message
    3. Generate a response (simplified — no full LangGraph streaming yet)
    4. Stream the response as SSE events
    5. Save the assistant message after streaming
    """
    # Verify ownership
    conversations = store.list_conversations(claims.user_id)
    if not any(c.conversation_id == conversation_id for c in conversations):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    # Save user message
    store.save_message(conversation_id, role="user", content=body.message)

    async def _stream():
        """Generate SSE events for the chat response."""
        # Simplified response — the full RAG pipeline integration
        # (LangGraph streaming) will be wired in a later task.
        response_text = (
            "I received your message. The full RAG pipeline integration "
            "is pending — this is a placeholder response."
        )
        source_refs = []

        # Stream token-by-token (split by words for a realistic SSE feel)
        tokens = response_text.split(" ")
        for i, token in enumerate(tokens):
            chunk = token if i == 0 else f" {token}"
            yield format_token_event(chunk)
            await asyncio.sleep(0)  # yield control

        # Emit sources event (empty for now)
        if source_refs:
            yield format_sources_event(source_refs)

        yield format_done_event()

        # Save assistant message after streaming completes
        store.save_message(
            conversation_id,
            role="assistant",
            content=response_text,
            source_references=source_refs,
        )

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
