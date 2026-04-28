"""MongoDB client initialization, database selection, collection references, and index creation."""

import logging

from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import ConnectionFailure

from app.core.config import settings

logger = logging.getLogger(__name__)


class MongoDB:
    """Manages the MongoDB connection, database, collection references, and indexes."""

    def __init__(self, uri: str = settings.MONGODB_URI, db_name: str = settings.MONGODB_DB_NAME):
        self._uri = uri
        self._db_name = db_name
        self._client: MongoClient | None = None
        self._db: Database | None = None

    @property
    def client(self) -> MongoClient:
        """Return the MongoClient, creating it on first access."""
        if self._client is None:
            self._client = MongoClient(self._uri)
        return self._client

    @property
    def db(self) -> Database:
        """Return the database handle."""
        if self._db is None:
            self._db = self.client[self._db_name]
        return self._db

    # -- Collection references --------------------------------------------------

    @property
    def conversations(self) -> Collection:
        """Conversations collection."""
        return self.db["conversations"]

    @property
    def messages(self) -> Collection:
        """Messages collection."""
        return self.db["messages"]

    @property
    def documents(self) -> Collection:
        """Documents collection (ingested PDF metadata)."""
        return self.db["documents"]

    # -- Index management -------------------------------------------------------

    def ensure_indexes(self) -> None:
        """Create required indexes if they do not already exist.

        Indexes created:
        - conversations: { user_id: 1, updated_at: -1 }
        - messages:      { conversation_id: 1, timestamp: 1 }
        - documents:     { uploaded_at: -1 }
        """
        self.conversations.create_index(
            [("user_id", ASCENDING), ("updated_at", DESCENDING)],
            name="idx_user_id_updated_at",
            background=True,
        )
        self.messages.create_index(
            [("conversation_id", ASCENDING), ("timestamp", ASCENDING)],
            name="idx_conversation_id_timestamp",
            background=True,
        )
        self.documents.create_index(
            [("uploaded_at", DESCENDING)],
            name="idx_uploaded_at",
            background=True,
        )
        logger.info("MongoDB indexes ensured for conversations, messages, and documents")

    # -- Health check -----------------------------------------------------------

    def ping(self) -> bool:
        """Return True if the MongoDB server is reachable."""
        try:
            self.client.admin.command("ping")
            return True
        except ConnectionFailure:
            return False

    # -- Lifecycle --------------------------------------------------------------

    def close(self) -> None:
        """Close the underlying MongoClient."""
        if self._client is not None:
            self._client.close()
            self._client = None
            self._db = None


# Module-level singleton used across the application
mongodb = MongoDB()
