"""Health check endpoints — liveness and readiness probes."""

import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.database import mongodb

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def liveness():
    """Liveness probe — confirms the application process is running."""
    return {"status": "ok"}


@router.get("/ready")
async def readiness():
    """Readiness probe — checks MongoDB connectivity."""
    if mongodb.ping():
        return {"status": "ok"}

    logger.error("Readiness probe failed: MongoDB connection unavailable")
    return JSONResponse(
        status_code=503,
        content={"status": "unavailable", "detail": "MongoDB connection failed"},
    )
