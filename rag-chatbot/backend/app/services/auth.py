"""AWS Cognito JWT validation service."""

import logging
from dataclasses import dataclass, field

import httpx
from jose import JWTError, jwk, jwt

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class TokenClaims:
    """Validated token claims extracted from a Cognito JWT."""

    user_id: str
    email: str
    groups: list[str] = field(default_factory=list)


class AuthenticationError(Exception):
    """Raised when JWT validation fails."""


class CognitoJWTValidator:
    """Fetches Cognito JWKS, caches keys, validates JWT signature + claims."""

    def __init__(
        self,
        region: str | None = None,
        user_pool_id: str | None = None,
        app_client_id: str | None = None,
    ) -> None:
        self._region = region or settings.AWS_REGION
        self._user_pool_id = user_pool_id or settings.COGNITO_USER_POOL_ID
        self._app_client_id = app_client_id or settings.COGNITO_APP_CLIENT_ID

        self._issuer = (
            f"https://cognito-idp.{self._region}.amazonaws.com/{self._user_pool_id}"
        )
        self._jwks_url = f"{self._issuer}/.well-known/jwks.json"
        self._jwks_cache: dict[str, dict] | None = None

    def _fetch_jwks(self) -> dict[str, dict]:
        """Fetch JWKS from Cognito and return a dict keyed by kid."""
        try:
            response = httpx.get(self._jwks_url, timeout=10.0)
            response.raise_for_status()
            keys = response.json().get("keys", [])
            return {key["kid"]: key for key in keys}
        except httpx.HTTPError as exc:
            logger.error("Failed to fetch JWKS from %s: %s", self._jwks_url, exc)
            if self._jwks_cache is not None:
                logger.warning("Using cached JWKS keys as fallback")
                return self._jwks_cache
            raise AuthenticationError("Unable to fetch signing keys") from exc

    def _get_signing_key(self, token: str) -> dict:
        """Extract kid from token header and find the matching JWK."""
        try:
            unverified_header = jwt.get_unverified_header(token)
        except JWTError as exc:
            raise AuthenticationError("Invalid token header") from exc

        kid = unverified_header.get("kid")
        if not kid:
            raise AuthenticationError("Token header missing kid")

        # Try cached keys first
        if self._jwks_cache and kid in self._jwks_cache:
            return self._jwks_cache[kid]

        # Fetch fresh keys
        self._jwks_cache = self._fetch_jwks()

        if kid not in self._jwks_cache:
            raise AuthenticationError(f"Signing key {kid} not found in JWKS")

        return self._jwks_cache[kid]

    def validate(self, token: str) -> TokenClaims:
        """Validate a Cognito JWT and return extracted claims.

        Verifies signature, expiration, issuer, and audience.
        Extracts sub, email, and cognito:groups claims.

        Raises:
            AuthenticationError: If the token is invalid, expired, or
                cannot be verified.
        """
        signing_key = self._get_signing_key(token)

        try:
            rsa_key = jwk.construct(signing_key)  # noqa: F841 – validates key format
        except Exception as exc:
            raise AuthenticationError("Invalid signing key format") from exc

        try:
            payload = jwt.decode(
                token,
                signing_key,
                algorithms=["RS256"],
                audience=self._app_client_id,
                issuer=self._issuer,
                options={
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Token has expired") from exc
        except jwt.JWTClaimsError as exc:
            raise AuthenticationError(f"Invalid token claims: {exc}") from exc
        except JWTError as exc:
            raise AuthenticationError(f"Token validation failed: {exc}") from exc

        sub = payload.get("sub")
        if not sub:
            raise AuthenticationError("Token missing sub claim")

        email = payload.get("email", "")
        groups = payload.get("cognito:groups", [])

        return TokenClaims(user_id=sub, email=email, groups=groups)


# Module-level singleton for use as a FastAPI dependency
jwt_validator = CognitoJWTValidator()
