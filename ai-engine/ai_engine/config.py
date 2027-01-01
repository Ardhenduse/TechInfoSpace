"""Configuration for the TechInfoSpace AI engine."""

from pathlib import Path
from urllib.parse import quote_plus, unquote

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AI_REPO_ROOT = Path(__file__).resolve().parents[2]


def resolve_storage_root(value: str, repo_root: Path = AI_REPO_ROOT) -> str:
    """Resolve relative STORAGE_ROOT values against the repository root consistently."""
    p = Path(value)
    if p.is_absolute():
        return str(p)
    return str((repo_root / p).resolve())


def normalize_database_url(value: str) -> str:
    """Percent-encode special characters (such as unencoded '@') in DB URL userinfo."""
    raw = value.strip()
    if not raw.startswith("postgresql") or "://" not in raw:
        return raw
    scheme, rest = raw.split("://", 1)
    authority, sep, path = rest.partition("/")
    if authority.count("@") <= 1:
        return raw
    userinfo, hostport = authority.rsplit("@", 1)
    if ":" in userinfo:
        user, password = userinfo.split(":", 1)
        safe_userinfo = f"{quote_plus(unquote(user))}:{quote_plus(unquote(password))}"
    else:
        safe_userinfo = quote_plus(unquote(userinfo))
    return f"{scheme}://{safe_userinfo}@{hostport}{sep}{path}"


class AIEngineSettings(BaseSettings):
    """Shared settings for embeddings, vector store, Ollama, and outbox workers."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/TechInfoSpaceDB"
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
    ollama_timeout_seconds: int = 120
    llm_provider: str = "ollama"
    antigravity_cli_bin: str = "agy"
    antigravity_model: str = "gemini-4-hydrogen"
    antigravity_timeout_seconds: float = 120.0
    embed_batch_size: int = 32

    storage_root: str = "./storage"
    outbox_poll_interval_seconds: float = 2.0
    outbox_batch_size: int = 20
    outbox_max_attempts: int = 5
    outbox_lock_timeout_seconds: int = 300

    @field_validator("database_url", mode="before")
    @classmethod
    def sanitize_database_url(cls, value: object) -> str:
        """Auto-encode unencoded '@' characters inside PostgreSQL passwords."""
        return normalize_database_url(str(value))

    @field_validator("storage_root", mode="before")
    @classmethod
    def normalize_storage_root(cls, value: object) -> str:
        """Keep relative storage paths anchored at the monorepo root."""
        return resolve_storage_root(str(value))
