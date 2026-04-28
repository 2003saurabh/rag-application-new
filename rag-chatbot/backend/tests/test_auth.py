"""Unit tests for CognitoJWTValidator."""

import json
import time
from unittest.mock import MagicMock, patch

import pytest
from jose import jwk, jwt

from app.services.auth import (
    AuthenticationError,
    CognitoJWTValidator,
    TokenClaims,
)

# ---------------------------------------------------------------------------
# Helpers – generate RSA key pair and sign JWTs for testing
# ---------------------------------------------------------------------------

from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization


def _generate_rsa_keypair():
    """Generate an RSA private key and return (private_key, jwk_dict)."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    # Export public numbers for JWK
    pub = private_key.public_key()
    pub_numbers = pub.public_numbers()

    def _int_to_base64url(n: int, length: int) -> str:
        import base64
        data = n.to_bytes(length, byteorder="big")
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    kid = "test-kid-1"
    jwk_dict = {
        "kty": "RSA",
        "kid": kid,
        "use": "sig",
        "alg": "RS256",
        "n": _int_to_base64url(pub_numbers.n, 256),
        "e": _int_to_base64url(pub_numbers.e, 3),
    }

    # PEM for python-jose signing
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return pem, jwk_dict, kid


PRIVATE_PEM, JWK_DICT, KID = _generate_rsa_keypair()

REGION = "us-east-1"
POOL_ID = "us-east-1_TestPool"
CLIENT_ID = "test-client-id"
ISSUER = f"https://cognito-idp.{REGION}.amazonaws.com/{POOL_ID}"


def _make_validator() -> CognitoJWTValidator:
    return CognitoJWTValidator(
        region=REGION,
        user_pool_id=POOL_ID,
        app_client_id=CLIENT_ID,
    )


def _sign_token(claims: dict, kid: str = KID, algorithm: str = "RS256") -> str:
    return jwt.encode(claims, PRIVATE_PEM, algorithm=algorithm, headers={"kid": kid})


def _valid_claims(**overrides) -> dict:
    now = int(time.time())
    base = {
        "sub": "user-123",
        "email": "user@example.com",
        "cognito:groups": ["users"],
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "iat": now - 60,
        "exp": now + 3600,
        "token_use": "id",
    }
    base.update(overrides)
    return base


def _mock_jwks_response(keys: list[dict] | None = None):
    """Return a mock httpx.get that returns the test JWKS."""
    if keys is None:
        keys = [JWK_DICT]
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"keys": keys}
    mock_resp.raise_for_status = MagicMock()
    return mock_resp


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestTokenClaims:
    def test_defaults(self):
        tc = TokenClaims(user_id="u1", email="a@b.com")
        assert tc.groups == []

    def test_with_groups(self):
        tc = TokenClaims(user_id="u1", email="a@b.com", groups=["admin"])
        assert tc.groups == ["admin"]


class TestValidateHappyPath:
    @patch("app.services.auth.httpx.get")
    def test_valid_token_returns_claims(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        token = _sign_token(_valid_claims())

        result = validator.validate(token)

        assert isinstance(result, TokenClaims)
        assert result.user_id == "user-123"
        assert result.email == "user@example.com"
        assert result.groups == ["users"]

    @patch("app.services.auth.httpx.get")
    def test_admin_groups_extracted(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        token = _sign_token(
            _valid_claims(**{"cognito:groups": ["admin", "users"]})
        )

        result = validator.validate(token)
        assert "admin" in result.groups
        assert "users" in result.groups

    @patch("app.services.auth.httpx.get")
    def test_missing_email_defaults_empty(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        claims = _valid_claims()
        del claims["email"]
        token = _sign_token(claims)

        result = validator.validate(token)
        assert result.email == ""

    @patch("app.services.auth.httpx.get")
    def test_missing_groups_defaults_empty(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        claims = _valid_claims()
        del claims["cognito:groups"]
        token = _sign_token(claims)

        result = validator.validate(token)
        assert result.groups == []


class TestValidateRejections:
    @patch("app.services.auth.httpx.get")
    def test_expired_token_raises(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        token = _sign_token(_valid_claims(exp=int(time.time()) - 100))

        with pytest.raises(AuthenticationError, match="expired"):
            validator.validate(token)

    @patch("app.services.auth.httpx.get")
    def test_wrong_audience_raises(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        token = _sign_token(_valid_claims(aud="wrong-client"))

        with pytest.raises(AuthenticationError):
            validator.validate(token)

    @patch("app.services.auth.httpx.get")
    def test_wrong_issuer_raises(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        token = _sign_token(_valid_claims(iss="https://evil.example.com"))

        with pytest.raises(AuthenticationError):
            validator.validate(token)

    @patch("app.services.auth.httpx.get")
    def test_missing_sub_raises(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        claims = _valid_claims()
        del claims["sub"]
        token = _sign_token(claims)

        with pytest.raises(AuthenticationError, match="sub"):
            validator.validate(token)

    def test_garbage_string_raises(self):
        validator = _make_validator()
        with pytest.raises(AuthenticationError):
            validator.validate("not-a-jwt")

    def test_empty_string_raises(self):
        validator = _make_validator()
        with pytest.raises(AuthenticationError):
            validator.validate("")

    @patch("app.services.auth.httpx.get")
    def test_unknown_kid_raises(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        # Sign with a different kid
        token = _sign_token(_valid_claims(), kid="unknown-kid")

        with pytest.raises(AuthenticationError, match="not found"):
            validator.validate(token)


class TestJWKSCaching:
    @patch("app.services.auth.httpx.get")
    def test_jwks_cached_after_first_fetch(self, mock_get):
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        token = _sign_token(_valid_claims())

        validator.validate(token)
        validator.validate(token)

        # JWKS fetched only once — second call uses cache
        assert mock_get.call_count == 1

    @patch("app.services.auth.httpx.get")
    def test_jwks_fetch_failure_without_cache_raises(self, mock_get):
        import httpx as httpx_mod
        mock_get.side_effect = httpx_mod.ConnectError("connection refused")
        validator = _make_validator()
        token = _sign_token(_valid_claims())

        with pytest.raises(AuthenticationError, match="signing keys"):
            validator.validate(token)

    @patch("app.services.auth.httpx.get")
    def test_jwks_fetch_failure_with_cache_uses_fallback(self, mock_get):
        import httpx as httpx_mod

        # First call succeeds, populating cache
        mock_get.return_value = _mock_jwks_response()
        validator = _make_validator()
        token = _sign_token(_valid_claims())
        validator.validate(token)

        # Second call fails — should use cached keys
        mock_get.side_effect = httpx_mod.ConnectError("connection refused")
        # Force cache miss on kid to trigger re-fetch attempt
        # But since the kid IS in cache, it should still work
        result = validator.validate(token)
        assert result.user_id == "user-123"
