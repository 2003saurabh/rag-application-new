"""Unit tests for chat and conversation management endpoints."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.routes.chat import _get_session_store
from app.main import app
from app.models.schemas import (
    ConversationHistory,
    ConversationSummary,
    MessageItem,
    SourceReference,
)
from app.services.auth import TokenClaims

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

_NOW = datetime(2024, 1, 15, 12, 0, 0, tzinfo=timezone.utc)

_FAKE_CLAIMS = TokenClaims(user_id="user-123", email="test@example.com", groups=[])

_CONV_SUMMARY = ConversationSummary(
    conversation_id="conv-aaa",
    title="Test Conversation",
    created_at=_NOW,
    updated_at=_NOW,
)


def _make_store_mock():
    """Return a MagicMock SessionStore with sensible defaults."""
    store = MagicMock()
    store.list_conversations.return_value = [_CONV_SUMMARY]
    store.create_conversation.return_value = _CONV_SUMMARY
    store.get_conversation_history.return_value = ConversationHistory(
        conversation_id="conv-aaa",
        messages=[
            MessageItem(
                role="user",
                content="Hello",
                source_references=[],
                timestamp=_NOW,
            ),
        ],
    )
    store.save_message.return_value = MessageItem(
        role="user",
        content="Hello",
        source_references=[],
        timestamp=_NOW,
    )
    store.delete_conversation.return_value = True
    return store


def _override_deps(store_mock):
    """Apply dependency overrides for auth and session store."""
    from app.api.dependencies import get_current_user

    app.dependency_overrides[get_current_user] = lambda: _FAKE_CLAIMS
    app.dependency_overrides[_get_session_store] = lambda: store_mock


def _clear_overrides():
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _cleanup():
    """Ensure dependency overrides are cleared after each test."""
    yield
    _clear_overrides()


# ---------------------------------------------------------------------------
# GET /api/conversations
# ---------------------------------------------------------------------------


class TestListConversations:
    def test_returns_user_conversations(self):
        store = _make_store_mock()
        _override_deps(store)
        client = TestClient(app)

        resp = client.get("/api/conversations")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["conversation_id"] == "conv-aaa"
        assert data[0]["title"] == "Test Conversation"
        store.list_conversations.assert_called_once_with("user-123")

    def test_returns_empty_list(self):
        store = _make_store_mock()
        store.list_conversations.return_value = []
        _override_deps(store)
        client = TestClient(app)

        resp = client.get("/api/conversations")

        assert resp.status_code == 200
        assert resp.json() == []

    def test_unauthenticated_returns_401(self):
        """Without auth override, the endpoint should reject."""
        _clear_overrides()
        client = TestClient(app)
        resp = client.get("/api/conversations")
        assert resp.status_code in (401, 403)


# ---------------------------------------------------------------------------
# POST /api/conversations
# ---------------------------------------------------------------------------


class TestCreateConversation:
    def test_creates_conversation(self):
        store = _make_store_mock()
        _override_deps(store)
        client = TestClient(app)

        resp = client.post("/api/conversations")

        assert resp.status_code == 201
        data = resp.json()
        assert data["conversation_id"] == "conv-aaa"
        store.create_conversation.assert_called_once_with("user-123")

    def test_unauthenticated_returns_401(self):
        _clear_overrides()
        client = TestClient(app)
        resp = client.post("/api/conversations")
        assert resp.status_code in (401, 403)


# ---------------------------------------------------------------------------
# GET /api/conversations/{conversation_id}
# ---------------------------------------------------------------------------


class TestGetConversationHistory:
    def test_returns_history(self):
        store = _make_store_mock()
        _override_deps(store)
        client = TestClient(app)

        resp = client.get("/api/conversations/conv-aaa")

        assert resp.status_code == 200
        data = resp.json()
        assert data["conversation_id"] == "conv-aaa"
        assert len(data["messages"]) == 1
        assert data["messages"][0]["role"] == "user"
        assert data["messages"][0]["content"] == "Hello"

    def test_not_found_for_other_user(self):
        store = _make_store_mock()
        store.list_conversations.return_value = []  # user owns nothing
        _override_deps(store)
        client = TestClient(app)

        resp = client.get("/api/conversations/conv-unknown")

        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self):
        _clear_overrides()
        client = TestClient(app)
        resp = client.get("/api/conversations/conv-aaa")
        assert resp.status_code in (401, 403)


# ---------------------------------------------------------------------------
# DELETE /api/conversations/{conversation_id}
# ---------------------------------------------------------------------------


class TestDeleteConversation:
    def test_deletes_conversation(self):
        store = _make_store_mock()
        _override_deps(store)
        client = TestClient(app)

        resp = client.delete("/api/conversations/conv-aaa")

        assert resp.status_code == 204
        store.delete_conversation.assert_called_once_with("conv-aaa")

    def test_not_found_for_other_user(self):
        store = _make_store_mock()
        store.list_conversations.return_value = []
        _override_deps(store)
        client = TestClient(app)

        resp = client.delete("/api/conversations/conv-unknown")

        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self):
        _clear_overrides()
        client = TestClient(app)
        resp = client.delete("/api/conversations/conv-aaa")
        assert resp.status_code in (401, 403)


# ---------------------------------------------------------------------------
# POST /api/chat/{conversation_id}
# ---------------------------------------------------------------------------


class TestSendMessage:
    def test_returns_sse_stream(self):
        store = _make_store_mock()
        _override_deps(store)
        client = TestClient(app)

        resp = client.post(
            "/api/chat/conv-aaa",
            json={"message": "Hello chatbot"},
        )

        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")

        # Verify SSE content
        body = resp.text
        assert "data: " in body
        assert "data: [DONE]\n\n" in body

    def test_saves_user_message(self):
        store = _make_store_mock()
        _override_deps(store)
        client = TestClient(app)

        resp = client.post(
            "/api/chat/conv-aaa",
            json={"message": "Hello chatbot"},
        )

        assert resp.status_code == 200
        # First call saves user message, second saves assistant message
        calls = store.save_message.call_args_list
        assert len(calls) == 2
        # User message
        assert calls[0].args == ("conv-aaa",)
        assert calls[0].kwargs == {"role": "user", "content": "Hello chatbot"}
        # Assistant message
        assert calls[1].args[0] == "conv-aaa"
        assert calls[1].kwargs["role"] == "assistant"

    def test_not_found_for_other_user(self):
        store = _make_store_mock()
        store.list_conversations.return_value = []
        _override_deps(store)
        client = TestClient(app)

        resp = client.post(
            "/api/chat/conv-unknown",
            json={"message": "Hello"},
        )

        assert resp.status_code == 404

    def test_empty_message_returns_422(self):
        store = _make_store_mock()
        _override_deps(store)
        client = TestClient(app)

        resp = client.post(
            "/api/chat/conv-aaa",
            json={"message": ""},
        )

        assert resp.status_code == 422

    def test_missing_message_returns_422(self):
        store = _make_store_mock()
        _override_deps(store)
        client = TestClient(app)

        resp = client.post("/api/chat/conv-aaa", json={})

        assert resp.status_code == 422

    def test_unauthenticated_returns_401(self):
        _clear_overrides()
        client = TestClient(app)
        resp = client.post(
            "/api/chat/conv-aaa",
            json={"message": "Hello"},
        )
        assert resp.status_code in (401, 403)
