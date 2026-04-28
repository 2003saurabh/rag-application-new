"""Unit tests for health check endpoints (liveness and readiness probes)."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


# ---------------------------------------------------------------------------
# GET /health — Liveness probe
# ---------------------------------------------------------------------------


class TestLivenessProbe:
    def test_returns_200_with_ok_status(self):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}

    def test_requires_no_auth(self):
        """Liveness probe must be accessible without any auth headers."""
        resp = client.get("/health")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# GET /health/ready — Readiness probe
# ---------------------------------------------------------------------------


class TestReadinessProbe:
    @patch("app.api.routes.health.mongodb")
    def test_returns_200_when_mongo_reachable(self, mock_mongodb):
        mock_mongodb.ping.return_value = True

        resp = client.get("/health/ready")

        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}
        mock_mongodb.ping.assert_called_once()

    @patch("app.api.routes.health.mongodb")
    def test_returns_503_when_mongo_unreachable(self, mock_mongodb):
        mock_mongodb.ping.return_value = False

        resp = client.get("/health/ready")

        assert resp.status_code == 503
        data = resp.json()
        assert data["status"] == "unavailable"
        assert data["detail"] == "MongoDB connection failed"
        mock_mongodb.ping.assert_called_once()

    def test_requires_no_auth(self):
        """Readiness probe must be accessible without any auth headers."""
        with patch("app.api.routes.health.mongodb") as mock_mongodb:
            mock_mongodb.ping.return_value = True
            resp = client.get("/health/ready")
            assert resp.status_code == 200
