"""Unit tests for MongoDB connection and collections setup."""

from unittest.mock import MagicMock, patch, call

import pytest
from pymongo import ASCENDING, DESCENDING
from pymongo.errors import ConnectionFailure

from app.core.database import MongoDB


class TestMongoDBInit:
    def test_default_settings(self):
        """MongoDB instance uses settings defaults when no args provided."""
        db = MongoDB()
        assert db._uri is not None
        assert db._db_name is not None
        assert db._client is None
        assert db._db is None

    def test_custom_uri_and_db_name(self):
        """MongoDB instance accepts custom URI and database name."""
        db = MongoDB(uri="mongodb://custom:27017", db_name="test_db")
        assert db._uri == "mongodb://custom:27017"
        assert db._db_name == "test_db"


class TestClientAndDbProperties:
    @patch("app.core.database.MongoClient")
    def test_client_created_lazily(self, mock_client_cls):
        """MongoClient is not created until .client is accessed."""
        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        assert db._client is None

        _ = db.client
        mock_client_cls.assert_called_once_with("mongodb://localhost:27017")
        assert db._client is not None

    @patch("app.core.database.MongoClient")
    def test_client_reused_on_second_access(self, mock_client_cls):
        """Accessing .client twice returns the same instance."""
        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        c1 = db.client
        c2 = db.client
        assert c1 is c2
        mock_client_cls.assert_called_once()

    @patch("app.core.database.MongoClient")
    def test_db_property_returns_database(self, mock_client_cls):
        """The .db property returns the database selected by db_name."""
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        db = MongoDB(uri="mongodb://localhost:27017", db_name="my_database")
        result = db.db

        mock_client.__getitem__.assert_called_once_with("my_database")
        assert result is mock_client.__getitem__.return_value


class TestCollectionReferences:
    @patch("app.core.database.MongoClient")
    def test_conversations_collection(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_db = MagicMock()
        mock_client.__getitem__.return_value = mock_db

        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        _ = db.conversations

        mock_db.__getitem__.assert_called_with("conversations")

    @patch("app.core.database.MongoClient")
    def test_messages_collection(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_db = MagicMock()
        mock_client.__getitem__.return_value = mock_db

        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        _ = db.messages

        mock_db.__getitem__.assert_called_with("messages")

    @patch("app.core.database.MongoClient")
    def test_documents_collection(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_db = MagicMock()
        mock_client.__getitem__.return_value = mock_db

        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        _ = db.documents

        mock_db.__getitem__.assert_called_with("documents")


class TestEnsureIndexes:
    @patch("app.core.database.MongoClient")
    def test_creates_all_three_indexes(self, mock_client_cls):
        """ensure_indexes creates the correct indexes on all three collections."""
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_db = MagicMock()
        mock_client.__getitem__.return_value = mock_db

        mock_conversations = MagicMock()
        mock_messages = MagicMock()
        mock_documents = MagicMock()

        def get_collection(name):
            return {
                "conversations": mock_conversations,
                "messages": mock_messages,
                "documents": mock_documents,
            }[name]

        mock_db.__getitem__.side_effect = get_collection

        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        db.ensure_indexes()

        # Conversations: { user_id: 1, updated_at: -1 }
        mock_conversations.create_index.assert_called_once_with(
            [("user_id", ASCENDING), ("updated_at", DESCENDING)],
            name="idx_user_id_updated_at",
            background=True,
        )

        # Messages: { conversation_id: 1, timestamp: 1 }
        mock_messages.create_index.assert_called_once_with(
            [("conversation_id", ASCENDING), ("timestamp", ASCENDING)],
            name="idx_conversation_id_timestamp",
            background=True,
        )

        # Documents: { uploaded_at: -1 }
        mock_documents.create_index.assert_called_once_with(
            [("uploaded_at", DESCENDING)],
            name="idx_uploaded_at",
            background=True,
        )


class TestPing:
    @patch("app.core.database.MongoClient")
    def test_ping_success(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        assert db.ping() is True
        mock_client.admin.command.assert_called_once_with("ping")

    @patch("app.core.database.MongoClient")
    def test_ping_failure(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.admin.command.side_effect = ConnectionFailure("unreachable")

        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        assert db.ping() is False


class TestClose:
    @patch("app.core.database.MongoClient")
    def test_close_resets_client(self, mock_client_cls):
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        _ = db.client  # trigger creation
        db.close()

        mock_client.close.assert_called_once()
        assert db._client is None
        assert db._db is None

    def test_close_when_not_connected_is_noop(self):
        db = MongoDB(uri="mongodb://localhost:27017", db_name="testdb")
        db.close()  # should not raise
        assert db._client is None
