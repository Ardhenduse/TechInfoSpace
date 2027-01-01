"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from ai_engine.config import normalize_database_url, resolve_storage_root
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """Core configuration for the TechInfoSpace FastAPI backend."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_ENV_FILE) if ROOT_ENV_FILE.exists() else ".env",
        extra="ignore",
    )

    app_name: str = "TechInfoSpace"
    app_env: str = "development"
    app_debug: bool = True
    api_v1_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    jwt_secret_key: str = "change-me-to-a-64-char-random-secret-key-for-local-dev-only"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 14
    allow_self_registration: bool = True

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "TechInfoSpaceDB"
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/TechInfoSpaceDB"
    database_pool_size: int = 10
    database_max_overflow: int = 20

    redis_url: str = ""
    vector_store_provider: str = "qdrant"
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_grpc_port: int = 6334
    qdrant_api_key: str = ""
    qdrant_prefer_grpc: bool = False
    qdrant_url: str = ""
    chroma_host: str = "localhost"
    chroma_port: int = 8001
    docling_base_url: str = "http://localhost:5001"
    docling_timeout_seconds: float = 600.0
    docling_do_ocr: bool = True
    docling_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    ollama_llm_model: str = "gemma4:latest"
    ollama_embed_model: str = "embeddinggemma-2:latest"
    llm_provider: str = "ollama"
    antigravity_cli_bin: str = "agy"
    antigravity_model: str = "gemini-4-hydrogen"
    antigravity_timeout_seconds: float = 120.0
    storage_root: str = "./storage"
    max_attachment_size_mb: int = 25
    rate_limit_rpm: int = 600
    rovo_rate_limit_rpm: int = 120

    @property
    def active_llm_model(self) -> str:
        """Return display identifier for the active LLM provider."""
        if self.llm_provider.strip().lower() == "antigravity_cli":
            return f"antigravity:{self.antigravity_model}"
        return self.ollama_llm_model

    @field_validator("database_url", mode="before")
    @classmethod
    def sanitize_database_url(cls, value: object) -> str:
        """Auto-encode unencoded '@' characters inside PostgreSQL passwords."""
        return normalize_database_url(str(value))

    @field_validator("storage_root", mode="before")
    @classmethod
    def normalize_storage_root(cls, value: object) -> str:
        """Keep relative storage paths anchored at the monorepo root."""
        return resolve_storage_root(str(value), repo_root=ROOT_ENV_FILE.parent)

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        """Support comma-separated strings or JSON arrays for CORS origins."""
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                import json

                return json.loads(stripped)
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(v) for v in value]
        return ["http://localhost:3000"]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
