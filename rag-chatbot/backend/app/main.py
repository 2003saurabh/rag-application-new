"""FastAPI application entry point."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.admin import router as admin_router
from app.api.routes.auth import router as auth_router
from app.api.routes.chat import router as chat_router
from app.api.routes.health import router as health_router
from app.core.config import settings
from app.core.logging import CorrelationIdMiddleware, setup_logging

# Initialise structured JSON logging
setup_logging(settings.LOG_LEVEL)

app = FastAPI(
    title="RAG Chatbot API",
    description="Production-grade RAG chatbot backend",
    version="1.0.0",
)

# Correlation ID middleware runs first (outermost)
app.add_middleware(CorrelationIdMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(admin_router)
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(health_router)
