"""Unit tests for auth middleware and role-based access dependencies."""

import time
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user, require_admin
from app.services.auth import TokenClaims

# Re-use key generation helpers from test_auth
from tests.test_auth import (
    CLIENT_ID,
    ISSUER,
    KID,
    PRIVATE_PEM,
    REGION,
    POOL_ID,
    _make_validator,
    _mock_jwks_response,
    _sign_token,
    _valid_claims,
)

# ---------------------------------------------------------------------------
# Test app wired with the real dependencies
# ---------------------------------------------------------------------------


def _build_app() -> FastAPI:
    app = FastAPI()

    @app.get("/protected")
    async def protected(claims: TokenClaims = pytest.importorskip("fastapi").Depends(get_current_user)):
        return {"user_id": claims.user_id, "email": claims.email, "groups": claims.groups}

    @app.get("/admin-only")
    async def admin_only(claims: TokenClaims = pytest.importorskip("fastapi").Depends(require_admin)):
        return {"user_id": claims.user_id, "admin": True}

    return app


app = _build_app()
client = TestClient(app)


# ---------------------------------------------------------------------------
# get_current_user tests
# ---------------------------------------------------------------------------


class TestGetCurrentUser:
    def test_missing_auth_header_returns_401(self):
        resp = client.get("/protected")
        assert resp.status_code == 401

    def test_invalid_token_returns_401(self):
        resp = client.get("/protected", headers={"Authorization": "Bearer garbage"})
        assert resp.status_code == 401

    @patch("app.api.dependencies.jwt_validator")
    def test_valid_token_returns_claims(self, mock_validator):
        mock_validator.validate.return_value = TokenClaims(
            user_id="u1", email="u@test.com", groups=["users"]
        )
        resp = client.get("/protected", headers={"Authorization": "Bearer valid-token"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["user_id"] == "u1"
        assert body["email"] == "u@test.com"
        assert body["groups"] == ["users"]

    @patch("app.api.dependencies.jwt_validator")
    def test_expired_token_returns_401(self, mock_validator):
        from app.services.auth import AuthenticationError

        mock_validator.validate.side_effect = AuthenticationError("Token has expired")
        resp = client.get("/protected", headers={"Authorization": "Bearer expired"})
        assert resp.status_code == 401
        assert "expired" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# require_admin tests
# ---------------------------------------------------------------------------


class TestRequireAdmin:
    @patch("app.api.dependencies.jwt_validator")
    def test_admin_user_allowed(self, mock_validator):
        mock_validator.validate.return_value = TokenClaims(
            user_id="admin1", email="admin@test.com", groups=["admin", "users"]
        )
        resp = client.get("/admin-only", headers={"Authorization": "Bearer admin-token"})
        assert resp.status_code == 200
        assert resp.json()["admin"] is True

    @patch("app.api.dependencies.jwt_validator")
    def test_non_admin_returns_403(self, mock_validator):
        mock_validator.validate.return_value = TokenClaims(
            user_id="user1", email="user@test.com", groups=["users"]
        )
        resp = client.get("/admin-only", headers={"Authorization": "Bearer user-token"})
        assert resp.status_code == 403

    @patch("app.api.dependencies.jwt_validator")
    def test_empty_groups_returns_403(self, mock_validator):
        mock_validator.validate.return_value = TokenClaims(
            user_id="user2", email="user2@test.com", groups=[]
        )
        resp = client.get("/admin-only", headers={"Authorization": "Bearer no-groups"})
        assert resp.status_code == 403

    def test_no_auth_on_admin_returns_401(self):
        resp = client.get("/admin-only")
        assert resp.status_code == 401
