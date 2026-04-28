"""Conversation and message repository backed by MongoDB."""

import uuid
from datetime import datetime, timezone

from app.core.database import mongodb
from app.models.schemas import (
    ConversationHistory,
    ConversationSummary,
    MessageItem,
    SourceReference,
)


class SessionStore:
    """Manages conversation and message persistence in MongoDB.

    All conversations are associated with an authenticated user_id
    (Cognito sub claim).
    """

    def __init__(self, db=None):
        self._db = db or mongodb

    # -- Public API -------------------------------------------------------------

    def create_conversation(self, user_id: str) -> ConversationSummary:
        """Create a new conversation for the given user.

        Returns a ConversationSummary with a generated UUID and default title.
        """
        now = datetime.now(timezone.utc)
        conversation_id = str(uuid.uuid4())
        doc = {
            "conversation_id": conversation_id,
            "user_id": user_id,
            "title": "New Conversation",
            "created_at": now,
            "updated_at": now,
        }
        self._db.conversations.insert_one(doc)
        return ConversationSummary(
            conversation_id=conversation_id,
            title=doc["title"],
            created_at=now,
            updated_at=now,
        )

    def list_conversations(self, user_id: str) -> list[ConversationSummary]:
        """Return all conversations for a user, sorted by updated_at descending."""
        cursor = (
            self._db.conversations.find({"user_id": user_id})
            .sort("updated_at", -1)
        )
        return [
            ConversationSummary(
                conversation_id=doc["conversation_id"],
                title=doc["title"],
                created_at=doc["created_at"],
                updated_at=doc["updated_at"],
            )
            for doc in cursor
        ]

    def get_conversation_history(self, conversation_id: str) -> ConversationHistory:
        """Return all messages for a conversation ordered by timestamp ascending."""
        cursor = (
            self._db.messages.find({"conversation_id": conversation_id})
            .sort("timestamp", 1)
        )
        messages = [
            MessageItem(
                role=doc["role"],
                content=doc["content"],
                source_references=[
                    SourceReference(**ref) for ref in doc.get("source_references", [])
                ],
                timestamp=doc["timestamp"],
            )
            for doc in cursor
        ]
        return ConversationHistory(
            conversation_id=conversation_id,
            messages=messages,
        )

    def save_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        source_references: list[SourceReference] | None = None,
    ) -> MessageItem:
        """Persist a message and update the parent conversation's updated_at.

        On the first user message in a conversation, auto-generates the
        conversation title from the message content (truncated to 50 chars).
        """
        now = datetime.now(timezone.utc)
        refs = [ref.model_dump() for ref in (source_references or [])]

        msg_doc = {
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "source_references": refs,
            "timestamp": now,
        }
        self._db.messages.insert_one(msg_doc)

        # Update conversation's updated_at
        self._db.conversations.update_one(
            {"conversation_id": conversation_id},
            {"$set": {"updated_at": now}},
        )

        # Auto-generate title from first user message
        if role == "user":
            self._maybe_update_title(conversation_id, content)

        return MessageItem(
            role=role,
            content=content,
            source_references=source_references or [],
            timestamp=now,
        )

    def delete_conversation(self, conversation_id: str) -> bool:
        """Delete a conversation and all its messages (cascade).

        Returns True if the conversation existed and was deleted.
        """
        result = self._db.conversations.delete_one(
            {"conversation_id": conversation_id}
        )
        self._db.messages.delete_many({"conversation_id": conversation_id})
        return result.deleted_count > 0

    # -- Private helpers --------------------------------------------------------

    def _maybe_update_title(self, conversation_id: str, content: str) -> None:
        """Set the conversation title from content if it still has the default title."""
        conv = self._db.conversations.find_one(
            {"conversation_id": conversation_id}
        )
        if conv and conv.get("title") == "New Conversation":
            title = content[:50].strip()
            if len(content) > 50:
                title += "..."
            self._db.conversations.update_one(
                {"conversation_id": conversation_id},
                {"$set": {"title": title}},
            )
