"""
Configuration management for AI Gateway
"""

from pathlib import Path
from functools import lru_cache
from typing import Optional

# Load the shared root .env FIRST — before pydantic-settings reads env vars.
# This matches the pattern used by voice-service and ensures LiveKit credentials
# are always present regardless of the CWD when uvicorn is started.
from dotenv import load_dotenv as _load_dotenv

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"
_load_dotenv(dotenv_path=_ROOT_ENV, override=True)

from pydantic_settings import BaseSettings, SettingsConfigDict  # noqa: E402
from pydantic import model_validator  # noqa: E402


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables
    """

    # Application
    APP_NAME: str = "MoneyOps AI Gateway"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    ENVIRONMENT: str = "development"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8001
    CORS_ALLOWED_ORIGINS: str = (
        "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"
    )

    # LLM Providers
    GROQ_API_KEY: str
    GROQ_API_KEY_FAST: Optional[str] = None
    ANTHROPIC_API_KEY: Optional[str] = None
    TAVILY_API_KEY: Optional[str] = None
    NEWS_API_KEY: Optional[str] = None
    SERPAPI_KEY: Optional[str] = None

    # LLM Models
    GROQ_MODEL: str = "openai/gpt-oss-20b"
    GROQ_MODEL_COMPLEX: str = "openai/gpt-oss-120b"  # For complex tasks

    # LLM Settings
    LLM_TEMPERATURE: float = 0.3
    LLM_MAX_TOKENS: int = 2000
    LLM_TIMEOUT: int = 30
    LLM_MAX_RETRIES: int = 3
    # Bulkhead: cap concurrent outbound LLM calls so one slow provider cannot
    # consume the whole event loop / connection pool.
    LLM_MAX_CONCURRENT_REQUESTS: int = 10

    # Backend Services
    BACKEND_BASE_URL: str = "http://127.0.0.1:8002"
    BACKEND_TIMEOUT: int = 30
    # Shared secret for service-to-service auth (AI-Gateway → Spring Boot backend)
    INTERNAL_SERVICE_TOKEN: str = "moneyops-internal-ai-gateway-service-secret-2024"

    @model_validator(mode="after")
    def validate_service_token(self) -> "Settings":
        import os

        env = os.environ.get("ENVIRONMENT", os.environ.get("NODE_ENV", "development"))
        default = "moneyops-internal-ai-gateway-service-secret-2024"
        if self.INTERNAL_SERVICE_TOKEN == default and env == "production":
            raise ValueError(
                "INTERNAL_SERVICE_TOKEN must be set to a non-default value in production. "
                "Generate a secure token and set it in your environment variables."
            )
        return self

    # Redis
    REDIS_HOST: str = "127.0.0.1"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: Optional[str] = None
    REDIS_TLS: bool = False  # Set True for Upstash / cloud Redis

    # Cache TTL (seconds)
    CACHE_TTL_SHORT: int = 300  # 5 minutes
    CACHE_TTL_MEDIUM: int = 1800  # 30 minutes
    CACHE_TTL_LONG: int = 3600  # 1 hour

    # Semantic cache
    CACHE_SEMANTIC_ENABLED: bool = True
    CACHE_SEMANTIC_THRESHOLD: float = 0.55  # precision-first; see benchmark results
    CACHE_SEMANTIC_TTL: int = 3600

    # Security
    JWT_SECRET_KEY: str = "your-secret-key-change-in-production"
    JWT_ALGORITHM: str = "HS256"

    # Rate Limiting
    RATE_LIMIT_REQUESTS: int = 100
    RATE_LIMIT_WINDOW: int = 60  # seconds

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"

    # Conversation Memory
    MAX_CONVERSATION_HISTORY: int = 10
    CONVERSATION_TTL: int = 3600  # 1 hour

    # Agent Settings
    AGENT_TIMEOUT: int = 60
    MAX_TOOL_ITERATIONS: int = 5

    # LiveKit
    LIVEKIT_URL: str = "wss://your-project.livekit.cloud"
    LIVEKIT_API_KEY: Optional[str] = None
    LIVEKIT_API_SECRET: Optional[str] = None

    # TReDS
    TREDS_API_KEY: Optional[str] = None
    TREDS_API_BASE_URL: str = "https://api.treds.in/v1"
    TREDS_ENABLED: bool = False
    TREDS_RXIL_API_URL: str = "https://api.rxil.in/v1"
    TREDS_M1XCHANGE_API_URL: str = "https://api.m1xchange.com/v1"
    TREDS_INVOICEMART_API_URL: str = "https://api.invoicemart.com/v1"

    # gRPC
    GRPC_ENABLED: bool = False
    GRPC_CLIENT_HOST: str = "localhost"
    GRPC_CLIENT_PORT: int = 50051
    GRPC_SERVER_PORT: int = 8006

    # Vector store
    PINECONE_API_KEY: Optional[str] = None
    PINECONE_HOST: Optional[str] = None
    PINECONE_INDEX_NAME: Optional[str] = None

    # RAG (retrieval augmented generation)
    RAG_NAMESPACE: str = "knowledge-base"
    RAG_CHUNK_STRATEGY: str = "auto"      # auto | fixed | sentence | recursive | markdown
    RAG_CHUNK_SIZE_CHARS: int = 800
    RAG_CHUNK_OVERLAP_CHARS: int = 120
    RAG_TOP_K: int = 5
    RAG_MIN_SCORE: float = 0.25
    RAG_UPSERT_BATCH: int = 50
    RAG_RERANK_ENABLED: bool = True
    RAG_RERANK_CANDIDATE_MULTIPLIER: int = 3  # candidate pool = top_k * multiplier
    RAG_RERANK_LEXICAL_WEIGHT: float = 0.35
    RAG_RERANK_MMR_LAMBDA: float = 0.75

    # TTS / misc
    CARTESIA_API_KEY: Optional[str] = None
    BUSINESS_NAME: str = "MoneyOps"
    VOICE_PROVIDER_CHECK_TIMEOUT_S: float = 5.0

    model_config = SettingsConfigDict(
        env_file=str(_ROOT_ENV),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",  # silently skip VITE_*, MONGODB_URI, etc. from the shared .env
    )


@lru_cache()
def get_settings() -> Settings:
    """
    Cached settings instance
    Returns the same instance on subsequent calls
    """
    return Settings()


def require_groq_key():
    """
    Ensure GROQ_API_KEY is present
    """
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is required")


def parse_cors_origins(raw: str) -> list[str]:
    """Parse a comma-separated CORS allowlist and reject credentialed wildcards."""
    origins = [origin.strip() for origin in (raw or "").split(",") if origin.strip()]
    if "*" in origins:
        raise ValueError(
            "CORS_ALLOWED_ORIGINS cannot contain '*' when credentials are enabled"
        )
    return origins


def filter_cors_origins(origins: list[str], environment: str) -> list[str]:
    """Drop loopback origins outside development so production fails closed."""
    if (environment or "").lower() in {"production", "prod"}:
        return [
            origin
            for origin in origins
            if "localhost" not in origin and "127.0.0.1" not in origin
        ]
    return origins


# Convenience function
settings = get_settings()
