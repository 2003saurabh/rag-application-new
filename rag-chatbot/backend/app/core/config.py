"""Application configuration loaded from environment variables."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Settings class loading all environment variables for the RAG chatbot backend."""

    # MongoDB
    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "rag_chatbot"

    # AWS General
    AWS_REGION: str = "ap-south-1"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""

    # AWS Cognito
    COGNITO_USER_POOL_ID: str = ""
    COGNITO_APP_CLIENT_ID: str = ""
    COGNITO_DOMAIN: str = ""

    # Vector Store
    VECTOR_STORE_BACKEND: str = "faiss"  # "faiss" or "mongo_atlas"
    FAISS_INDEX_PATH: str = "/data/faiss_index"

    # AWS S3
    S3_DOCUMENTS_BUCKET: str = ""

    # AWS Bedrock Models
    BEDROCK_CHAT_MODEL_ID: str = "anthropic.claude-3-sonnet-20240229-v1:0"
    BEDROCK_EMBED_MODEL_ID: str = "amazon.titan-embed-text-v2:0"

    # CORS
    FRONTEND_ORIGIN: str = "http://localhost:3000"

    # Document Processing
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 200

    # Logging
    LOG_LEVEL: str = "INFO"

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
