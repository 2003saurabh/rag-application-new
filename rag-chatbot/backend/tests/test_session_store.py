"""Unit tests for SessionStore conversation and message repository."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.models.schemas import (
    ConversationHistory,
    ConversationSummary,
    MessageItem,
    SourceReference,
)
from app.services.session_store import SessionStore


@pytest.fixture
def mock_db():
    """Return a mock MongoDB instance with conversations and messages collections."""
    db = MagicMock()
    db.conversations = MagicMock()
    db.messages = MagicMock()
    return db


@pytest.fixture
def store(mock_db):
    return SessionStore(db=mock_db)


class TestCreateConversation:
    def test_creates_conversation_with_default_title(self, store, mock_db):
        result = store.create_conversation("user-123")

        assert isinstance(result, ConversationSummary)
        assert result.title == "New Conversation"
        assert result.conversation_id  # non-empty UUID
        mock_db.conversations.insert_one.assert_called_once()

    def test_associates_conversation_with_user_id(self, store, mock_db):
        store.create_conversation("user-abc")

        inserted = mock_db.conversations.insert_one.call_args[0][0]
        assert inserted["user_id"] == "user-abc"

    def test_sets_timestamps(self, store, mock_db):
        result = store.create_conversation("user-1")

        assert result.created_at is not None
        assert result.updated_at is not None
        assert result.created_at == result.updated_at


class TestListConversations:
    def test_returns_conversations_for_user(self, store, mock_db):
        now = datetime.now(timezone.utc)
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = [
            {
                "conversation_id": "conv-1",
                "user_id": "user-1",
                "title": "First",
                "created_at": now,
                "updated_at": now,
            }
        ]
        mock_db.conversations.find.return_value = mock_cursor

        result = store.list_conversations("user-1")

        assert len(result) == 1
        assert result[0].conversation_id == "conv-1"
        assert result[0].title == "First"
        mock_db.conversations.find.assert_called_once_with({"user_id": "user-1"})

    def test_returns_empty_list_for_no_conversations(self, store, mock_db):
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = []
        mock_db.conversations.find.return_value = mock_cursor

        result = store.list_conversations("user-none")
        assert result == []

    def test_sorts_by_updated_at_descending(self, store, mock_db):
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = []
        mock_db.conversations.find.return_value = mock_cursor

        store.list_conversations("user-1")
        mock_cursor.sort.assert_called_once_with("updated_at", -1)


class TestGetConversationHistory:
    def test_returns_messages_ordered_by_timestamp(self, store, mock_db):
        now = datetime.now(timezone.utc)
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = [
            {
                "conversation_id": "conv-1",
                "role": "user",
                "content": "Hello",
                "source_references": [],
                "timestamp": now,
            },
            {
                "conversation_id": "conv-1",
                "role": "assistant",
                "content": "Hi there!",
                "source_references": [{"filename": "doc.pdf", "page_number": 1}],
                "timestamp": now,
            },
        ]
        mock_db.messages.find.return_value = mock_cursor

        result = store.get_conversation_history("conv-1")

        assert isinstance(result, ConversationHistory)
        assert result.conversation_id == "conv-1"
        assert len(result.messages) == 2
        assert result.messages[0].role == "user"
        assert result.messages[1].source_references[0].filename == "doc.pdf"

    def test_sorts_by_timestamp_ascending(self, store, mock_db):
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = []
        mock_db.messages.find.return_value = mock_cursor

        store.get_conversation_history("conv-1")
        mock_cursor.sort.assert_called_once_with("timestamp", 1)

    def test_returns_empty_messages_for_new_conversation(self, store, mock_db):
        mock_cursor = MagicMock()
        mock_cursor.sort.return_value = []
        mock_db.messages.find.return_value = mock_cursor

        result = store.get_conversation_history("conv-new")
        assert result.messages == []


class TestSaveMessage:
    def test_saves_user_message(self, store, mock_db):
        # First user message triggers title update check
        mock_db.conversations.find_one.return_value = {
            "conversation_id": "conv-1",
            "title": "New Conversation",
        }

        result = store.save_message("conv-1", "user", "Hello world")

        assert isinstance(result, MessageItem)
        assert result.role == "user"
        assert result.content == "Hello world"
        assert result.source_references == []
        mock_db.messages.insert_one.assert_called_once()

    def test_saves_assistant_message_with_sources(self, store, mock_db):
        refs = [SourceReference(filename="doc.pdf", page_number=3)]
        result = store.save_message("conv-1", "assistant", "Answer", refs)

        assert result.role == "assistant"
        assert len(result.source_references) == 1
        assert result.source_references[0].filename == "doc.pdf"

    def test_updates_conversation_updated_at(self, store, mock_db):
        mock_db.conversations.find_one.return_value = {
            "conversation_id": "conv-1",
            "title": "Already titled",
        }

        store.save_message("conv-1", "user", "msg")

        # First update_one call should be the updated_at update
        first_call = mock_db.conversations.update_one.call_args_list[0]
        assert first_call[0][0] == {"conversation_id": "conv-1"}
        assert "updated_at" in first_call[0][1]["$set"]
        assert isinstance(first_call[0][1]["$set"]["updated_at"], datetime)

    def test_auto_generates_title_from_first_user_message(self, store, mock_db):
        mock_db.conversations.find_one.return_value = {
            "conversation_id": "conv-1",
            "title": "New Conversation",
        }

        store.save_message("conv-1", "user", "What is machine learning?")

        # Should have two update_one calls: updated_at + title
        assert mock_db.conversations.update_one.call_count == 2

    def test_does_not_update_title_if_already_set(self, store, mock_db):
        mock_db.conversations.find_one.return_value = {
            "conversation_id": "conv-1",
            "title": "Custom Title",
        }

        store.save_message("conv-1", "user", "Another message")

        # Only one update_one call for updated_at, no title update
        assert mock_db.conversations.update_one.call_count == 1

    def test_truncates_long_title_to_50_chars(self, store, mock_db):
        mock_db.conversations.find_one.return_value = {
            "conversation_id": "conv-1",
            "title": "New Conversation",
        }
        long_msg = "A" * 100

        store.save_message("conv-1", "user", long_msg)

        # Find the title update call
        title_call = mock_db.conversations.update_one.call_args_list[-1]
        new_title = title_call[0][1]["$set"]["title"]
        assert len(new_title) <= 53  # 50 chars + "..."
        assert new_title.endswith("...")

    def test_assistant_message_does_not_trigger_title_update(self, store, mock_db):
        store.save_message("conv-1", "assistant", "Response text")

        # Only one update_one call for updated_at
        assert mock_db.conversations.update_one.call_count == 1


class TestDeleteConversation:
    def test_deletes_conversation_and_messages(self, store, mock_db):
        mock_db.conversations.delete_one.return_value = MagicMock(deleted_count=1)

        result = store.delete_conversation("conv-1")

        assert result is True
        mock_db.conversations.delete_one.assert_called_once_with(
            {"conversation_id": "conv-1"}
        )
        mock_db.messages.delete_many.assert_called_once_with(
            {"conversation_id": "conv-1"}
        )

    def test_returns_false_if_conversation_not_found(self, store, mock_db):
        mock_db.conversations.delete_one.return_value = MagicMock(deleted_count=0)

        result = store.delete_conversation("nonexistent")

        assert result is False

    def test_always_attempts_message_cleanup(self, store, mock_db):
        """Messages are cleaned up even if conversation wasn't found."""
        mock_db.conversations.delete_one.return_value = MagicMock(deleted_count=0)

        store.delete_conversation("conv-1")

        mock_db.messages.delete_many.assert_called_once_with(
            {"conversation_id": "conv-1"}
        )
