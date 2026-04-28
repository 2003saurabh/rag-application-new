"""FastAPI dependencies for authentication and role-based access control."""

import logging

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services.auth import AuthenticationError, TokenClaims, jwt_validator

logger = logging.getLogger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> TokenClaims:
    """Validate the JWT from the Authorization header and return token claims.

    Raises HTTPException 401 when the token is missing or invalid.
    """
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        claims = jwt_validator.validate(credentials.credentials)
    except AuthenticationError as exc:
        logger.warning("JWT validation failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return claims


async def require_admin(
    claims: TokenClaims = Depends(get_current_user),
) -> TokenClaims:
    """Ensure the authenticated user belongs to the 'admin' group.

    Raises HTTPException 403 when the user is not an admin.
    """
    if "admin" not in claims.groups:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return claims
