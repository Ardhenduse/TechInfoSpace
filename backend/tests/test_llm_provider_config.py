"""Tests for LLM_PROVIDER settings while keeping Ollama embeddings intact."""

from app.core.config import Settings
from app.services import rovo_assist_service, rovo_service


def test_settings_active_llm_model_preserves_ollama_embeddings() -> None:
    s_ollama = Settings(llm_provider="ollama", ollama_llm_model="gemma4:latest")
    assert s_ollama.active_llm_model == "gemma4:latest"
    assert s_ollama.ollama_embed_model == "embeddinggemma-2:latest"

    s_agy = Settings(
        llm_provider="antigravity_cli",
        antigravity_model="gemini-4-neon",
    )
    assert s_agy.active_llm_model == "antigravity:gemini-4-neon"
    assert s_agy.ollama_embed_model == "embeddinggemma-2:latest"


def test_services_wire_antigravity_provider(monkeypatch) -> None:
    custom = Settings(
        llm_provider="antigravity_cli",
        antigravity_cli_bin="agy",
        antigravity_model="gemini-4-carbon",
    )
    monkeypatch.setattr(rovo_service, "get_settings", lambda: custom)
    monkeypatch.setattr(rovo_assist_service, "get_settings", lambda: custom)
    rovo_service.set_rovo_orchestrator_override(None)
    rovo_assist_service.set_authoring_llm_override(None)

    orch = rovo_service.get_orchestrator()
    gen = rovo_assist_service._get_generator()

    assert orch.llm_provider == "antigravity_cli"
    assert orch.antigravity_model == "gemini-4-carbon"
    assert getattr(gen, "model_name", None) == "gemini-4-carbon"


def test_database_url_auto_encodes_unencoded_at_in_password() -> None:
    s = Settings(
        database_url="postgresql+asyncpg://postgres:MyPass@123@localhost:5433/TechInfoSpaceDB"
    )
    assert s.database_url == (
        "postgresql+asyncpg://postgres:MyPass%40123@localhost:5433/TechInfoSpaceDB"
    )
