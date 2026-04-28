"""Unit tests for auth route endpoints (token exchange and refresh)."""

from unittest.mock import AsyncMock, patch, MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

COGNITO_TOKEN_SUCCESS = {
    "access_token": "access-abc",
    "id_token": "id-xyz",
    "refresh_token": "refresh-123",
    "token_type": "Bearer",
    "expires_in": 3600,
}

COGNITO_REFRESH_SUCCESS = {
    "access_token": "new-access-abc",
    "id_token": "new-id-xyz",
    "token_type": "Bearer",
    "expires_in": 3600,
}


def _mock_cognito_response(status_code: int = 200, json_data: dict | None = None):
    """Build a mock httpx.Response."""
    resp = httpx.Response(
        status_code=status_code,
        json=json_data or {},
        request=httpx.Request("POST", "https://example.auth.amazoncognito.com/oauth2/token"),
    )
    return resp


# ---------------------------------------------------------------------------
# POST /api/auth/token
# ---------------------------------------------------------------------------


class TestExchangeToken:
    @patch("app.api.routes.auth.httpx.AsyncClient")
    def test_success(self, mock_client_cls):
        mock_client = AsyncMock()
        mock_client.post.return_value = _mock_cognito_response(200, COGNITO_TOKEN_SUCCESS)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        resp = client.post(
            "/api/auth/token",
            json={"code": "auth-code-abc", "redirect_uri": "http://localhost:3000/callback"},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["access_token"] == "access-abc"
        assert data["id_token"] == "id-xyz"
        assert data["refresh_token"] == "refresh-123"
        assert data["token_type"] == "Bearer"
        assert data["expires_in"] == 3600

    @patch("app.api.routes.auth.httpx.AsyncClient")
    def test_invalid_code_returns_401(self, mock_client_cls):
        mock_client = AsyncMock()
        mock_client.post.return_value = _mock_cognito_response(400, {"error": "invalid_grant"})
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        resp = client.post(
            "/api/auth/token",
            json={"code": "bad-code", "redirect_uri": "http://localhost:3000/callback"},
        )

        assert resp.status_code == 401
        assert "Invalid authorization code" in resp.json()["detail"]

    @patch("app.api.routes.auth.httpx.AsyncClient")
    def test_cognito_unreachable_returns_502(self, mock_client_cls):
        mock_client = AsyncMock()
        mock_client.post.side_effect = httpx.ConnectError("connection refused")
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        resp = client.post(
            "/api/auth/token",
            json={"code": "auth-code", "redirect_uri": "http://localhost:3000/callback"},
        )

        assert resp.status_code == 502
        assert "authentication service" in resp.json()["detail"]

    def test_missing_code_returns_422(self):
        resp = client.post(
            "/api/auth/token",
            json={"redirect_uri": "http://localhost:3000/callback"},
        )
        assert resp.status_code == 422

    def test_missing_redirect_uri_returns_422(self):
        resp = client.post(
            "/api/auth/token",
            json={"code": "auth-code"},
        )
        assert resp.status_code == 422

    def test_empty_code_returns_422(self):
        resp = client.post(
            "/api/auth/token",
            json={"code": "", "redirect_uri": "http://localhost:3000/callback"},
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# POST /api/auth/refresh
# ---------------------------------------------------------------------------


class TestRefreshToken:
    @patch("app.api.routes.auth.httpx.AsyncClient")
    def test_success(self, mock_client_cls):
        mock_client = AsyncMock()
        mock_client.post.return_value = _mock_cognito_response(200, COGNITO_REFRESH_SUCCESS)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        resp = client.post(
            "/api/auth/refresh",
            json={"refresh_token": "refresh-123"},
        )

        assert resp.status_code == 200
        data = resp.json()
        assert data["access_token"] == "new-access-abc"
        assert data["id_token"] == "new-id-xyz"
        assert data["token_type"] == "Bearer"
        assert data["expires_in"] == 3600
        # Cognito refresh doesn't always return a new refresh_token
        assert data["refresh_token"] is None

    @patch("app.api.routes.auth.httpx.AsyncClient")
    def test_invalid_refresh_token_returns_401(self, mock_client_cls):
        mock_client = AsyncMock()
        mock_client.post.return_value = _mock_cognito_response(400, {"error": "invalid_grant"})
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        resp = client.post(
            "/api/auth/refresh",
            json={"refresh_token": "expired-token"},
        )

        assert resp.status_code == 401
        assert "Invalid or expired refresh token" in resp.json()["detail"]

    @patch("app.api.routes.auth.httpx.AsyncClient")
    def test_cognito_unreachable_returns_502(self, mock_client_cls):
        mock_client = AsyncMock()
        mock_client.post.side_effect = httpx.ConnectError("connection refused")
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        resp = client.post(
            "/api/auth/refresh",
            json={"refresh_token": "refresh-123"},
        )

        assert resp.status_code == 502

    def test_missing_refresh_token_returns_422(self):
        resp = client.post("/api/auth/refresh", json={})
        assert resp.status_code == 422

    def test_empty_refresh_token_returns_422(self):
        resp = client.post("/api/auth/refresh", json={"refresh_token": ""})
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Verify Cognito payload construction
# ---------------------------------------------------------------------------


class TestCognitoPayload:
    @patch("app.api.routes.auth.httpx.AsyncClient")
    def test_token_sends_correct_grant_type(self, mock_client_cls):
        mock_client = AsyncMock()
        mock_client.post.return_value = _mock_cognito_response(200, COGNITO_TOKEN_SUCCESS)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        client.post(
            "/api/auth/token",
            json={"code": "abc", "redirect_uri": "http://localhost:3000/callback"},
        )

        call_kwargs = mock_client.post.call_args
        sent_data = call_kwargs.kwargs.get("data", {})
        assert sent_data["grant_type"] == "authorization_code"
        assert sent_data["code"] == "abc"
        assert sent_data["redirect_uri"] == "http://localhost:3000/callback"

    @patch("app.api.routes.auth.httpx.AsyncClient")
    def test_refresh_sends_correct_grant_type(self, mock_client_cls):
        mock_client = AsyncMock()
        mock_client.post.return_value = _mock_cognito_response(200, COGNITO_REFRESH_SUCCESS)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client_cls.return_value = mock_client

        client.post(
            "/api/auth/refresh",
            json={"refresh_token": "rt-abc"},
        )

        call_kwargs = mock_client.post.call_args
        sent_data = call_kwargs.kwargs.get("data", {})
        assert sent_data["grant_type"] == "refresh_token"
        assert sent_data["refresh_token"] == "rt-abc"
