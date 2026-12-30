"""Tests for headless Antigravity CLI (`agy -p`) LLM integration."""

import asyncio
from typing import Any
from uuid import uuid4

import pytest
from ai_engine.agents.antigravity_cli import AntigravityCliTextGenerator
from ai_engine.agents.coordinator import RovoOrchestrator
from ai_engine.agents.tools.context import ToolExecutionContext
from ai_engine.agents.workflows import OllamaTextGenerator, build_text_generator


class _FakeStreamReader:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)

    async def read(self, _n: int = -1) -> bytes:
        if not self._chunks:
            return b""
        return self._chunks.pop(0)


class _FakeSubprocess:
    def __init__(self, chunks: list[bytes], *, returncode: int = 0, stderr: bytes = b"") -> None:
        self.stdout = _FakeStreamReader(chunks)
        self.stderr = _FakeStreamReader([stderr] if stderr else [])
        self.returncode: int | None = None
        self._final_rc = returncode
        self._full_stdout = b"".join(chunks)
        self._stderr_bytes = stderr

    async def communicate(self) -> tuple[bytes, bytes]:
        self.returncode = self._final_rc
        return self._full_stdout, self._stderr_bytes

    async def wait(self) -> int:
        self.returncode = self._final_rc
        return self._final_rc

    def terminate(self) -> None:
        self.returncode = -15

    def kill(self) -> None:
        self.returncode = -9


class _MinimalRovoAdapter:
    def __init__(self, allowed_page_id: str) -> None:
        self.allowed_page_id = allowed_page_id

    async def search_pages(
        self, *, query: str, space_id: str | None, limit: int, mode: str
    ) -> list[dict[str, Any]]:
        return [
            {
                "page_id": self.allowed_page_id,
                "space_id": "sp-1",
                "page_title": "Antigravity LLM Switch",
                "section_title": "Overview",
                "heading_path": "Antigravity LLM Switch > Overview",
                "page_version": 1,
                "snippet": "Embeddings stay on Ollama while LLMs can use agy.",
                "score": 0.95,
            }
        ]

    async def get_page(self, *, page_id: str) -> dict[str, Any]:
        return {
            "page_id": page_id,
            "space_id": "sp-1",
            "title": "Antigravity LLM Switch",
            "version": 1,
            "content_md": "Full document content.",
        }


def test_build_text_generator_selects_provider() -> None:
    ollama_gen = build_text_generator(llm_provider="ollama", ollama_model="gemma4:latest")
    agy_gen = build_text_generator(
        llm_provider="antigravity_cli", antigravity_model="gemini-4-neon"
    )
    assert isinstance(ollama_gen, OllamaTextGenerator)
    assert isinstance(agy_gen, AntigravityCliTextGenerator)
    assert agy_gen.model_name == "gemini-4-neon"


@pytest.mark.asyncio
async def test_antigravity_cli_generate_and_missing_binary_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr("shutil.which", lambda _name: None)
    monkeypatch.setattr("ai_engine.agents.antigravity_cli.Path.home", lambda: tmp_path)
    gen = AntigravityCliTextGenerator(cli_bin="agy", model_name="gemini-4-hydrogen")
    with pytest.raises(RuntimeError, match="not found on PATH"):
        await gen.generate("sys", "usr")

    captured: dict[str, Any] = {}

    async def fake_exec(*cmd: str, **_kwargs: Any) -> _FakeSubprocess:
        captured["cmd"] = cmd
        return _FakeSubprocess([b"Generated markdown summary."])

    monkeypatch.setattr("shutil.which", lambda _name: "/usr/local/bin/agy")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    out = await gen.generate("Be concise.", "Summarize docs.")
    assert out == "Generated markdown summary."
    assert captured["cmd"][0] == "/usr/local/bin/agy"
    assert "-p" in captured["cmd"]
    assert "--model" in captured["cmd"]
    assert "gemini-4-hydrogen" in captured["cmd"]


@pytest.mark.asyncio
async def test_rovo_orchestrator_streams_via_antigravity_cli(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allowed_id = str(uuid4())
    captured: dict[str, Any] = {}

    async def fake_exec(*cmd: str, **_kwargs: Any) -> _FakeSubprocess:
        captured["cmd"] = cmd
        return _FakeSubprocess(
            [
                b"TechInfoSpace keeps Ollama embeddings ",
                f"and uses Antigravity [{allowed_id}].".encode(),
            ]
        )

    monkeypatch.setattr("shutil.which", lambda _name: "C:\\Tools\\agy.cmd")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    orchestrator = RovoOrchestrator(
        llm_provider="antigravity_cli",
        antigravity_cli_bin="agy",
        antigravity_model="gemini-4-carbon",
    )
    ctx = ToolExecutionContext(
        user_id=uuid4(),
        workspace_id=uuid4(),
        conversation_id=uuid4(),
        correlation_id="corr-agy-1",
        backend=_MinimalRovoAdapter(allowed_id),  # type: ignore[arg-type]
    )

    events = [
        ev
        async for ev in orchestrator.stream_chat(
            ctx=ctx,
            user_message="How does LLM switching work?",
        )
    ]
    event_names = [e.event for e in events]
    assert "tool_status" in event_names
    assert "sources" in event_names
    assert "token" in event_names
    assert event_names[-1] == "done"

    done_data = events[-1].data
    assert f"[{allowed_id}]" in done_data["content"]
    assert [c["page_id"] for c in done_data["citations"]] == [allowed_id]
    trace_tools = [t["tool"] for t in done_data["tool_trace"]]
    assert "hybrid_search" in trace_tools
    assert "context_packing" in trace_tools
    assert "llm_generation" in trace_tools
    assert "citation_validation" in trace_tools
    assert "gemini-4-carbon" in captured["cmd"]
    # Verify untrusted RAG delimiter is present in the prompt passed to agy -p
    prompt_arg = captured["cmd"][captured["cmd"].index("-p") + 1]
    assert f'<document_chunk page_id="{allowed_id}"' in prompt_arg


@pytest.mark.asyncio
async def test_antigravity_cli_falls_back_to_popen_on_not_implemented(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    async def raise_not_implemented(*_args: Any, **_kwargs: Any) -> Any:
        raise NotImplementedError()

    monkeypatch.setattr("shutil.which", lambda _name: sys.executable)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", raise_not_implemented)

    gen = AntigravityCliTextGenerator(cli_bin="agy", model_name="gemini-4-hydrogen")
    monkeypatch.setattr(
        gen,
        "_build_args",
        lambda _prompt: (
            sys.executable,
            ["-c", "import sys; sys.stdout.write('Hello '); sys.stdout.flush(); sys.stdout.write('world!')"],
        ),
    )

    # Verify generate() fallback
    out = await gen.generate("sys", "usr")
    assert out == "Hello world!"

    # Verify stream_generate() fallback
    chunks = [c async for c in gen.stream_generate("sys", "usr")]
    assert "".join(chunks) == "Hello world!"

    # Verify non-zero exit code raises RuntimeError in fallback
    monkeypatch.setattr(
        gen,
        "_build_args",
        lambda _prompt: (
            sys.executable,
            ["-c", "import sys; sys.stderr.write('auth failed'); sys.exit(2)"],
        ),
    )
    with pytest.raises(RuntimeError, match="exited with status 2: auth failed"):
        await gen.generate("sys", "usr")

    with pytest.raises(RuntimeError, match="exited with status 2: auth failed"):
        _ = [c async for c in gen.stream_generate("sys", "usr")]
