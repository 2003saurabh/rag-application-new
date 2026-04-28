"""Authentication endpoints — proxy to Cognito token endpoint."""

import logging

import httpx
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.core.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class TokenRequest(BaseModel):
    """Request body for exchanging an authorization code for tokens."""

    code: str = Field(..., min_length=1)
    redirect_uri: str = Field(..., min_length=1)


class RefreshRequest(BaseModel):
    """Request body for refreshing an access token."""

    refresh_token: str = Field(..., min_length=1)


class TokenResponse(BaseModel):
    """Token response returned to the client."""

    access_token: str
    id_token: str
    token_type: str
    expires_in: int
    refresh_token: str | None = None


def _cognito_token_url() -> str:
    """Build the Cognito token endpoint URL."""
    domain = settings.COGNITO_DOMAIN.rstrip("/")
    return f"{domain}/oauth2/token"


@router.post("/token", response_model=TokenResponse)
async def exchange_token(body: TokenRequest) -> TokenResponse:
    """Exchange a Cognito authorization code for access, id, and refresh tokens."""
    payload = {
        "grant_type": "authorization_code",
        "client_id": settings.COGNITO_APP_CLIENT_ID,
        "code": body.code,
        "redirect_uri": body.redirect_uri,
    }

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                _cognito_token_url(),
                data=payload,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=10.0,
            )
    except httpx.HTTPError as exc:
        logger.error("Failed to reach Cognito token endpoint: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach authentication service",
        ) from exc

    if resp.status_code != 200:
        logger.warning(
            "Cognito token exchange failed: status=%s body=%s",
            resp.status_code,
            resp.text,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization code or redirect URI",
        )

    data = resp.json()
    return TokenResponse(
        access_token=data["access_token"],
        id_token=data["id_token"],
        token_type=data.get("token_type", "Bearer"),
        expires_in=data.get("expires_in", 3600),
        refresh_token=data.get("refresh_token"),
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(body: RefreshRequest) -> TokenResponse:
    """Use a refresh token to obtain new access and id tokens from Cognito."""
    payload = {
        "grant_type": "refresh_token",
        "client_id": settings.COGNITO_APP_CLIENT_ID,
        "refresh_token": body.refresh_token,
    }

    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                _cognito_token_url(),
                data=payload,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=10.0,
            )
    except httpx.HTTPError as exc:
        logger.error("Failed to reach Cognito token endpoint: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach authentication service",
        ) from exc

    if resp.status_code != 200:
        logger.warning(
            "Cognito token refresh failed: status=%s body=%s",
            resp.status_code,
            resp.text,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    data = resp.json()
    return TokenResponse(
        access_token=data["access_token"],
        id_token=data["id_token"],
        token_type=data.get("token_type", "Bearer"),
        expires_in=data.get("expires_in", 3600),
        refresh_token=data.get("refresh_token"),
    )
