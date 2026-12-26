"""Headless Antigravity CLI (`agy -p`) LLM adapter keeping Ollama embeddings untouched."""

import asyncio
import contextlib
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

LlmCallFn = Callable[[str, str], Awaitable[str]]


def resolve_agy_executable(cli_bin: str = "agy") -> str:
    """Resolve the Antigravity CLI executable path or raise a descriptive error."""
    resolved = shutil.which(cli_bin)
    if resolved:
        return resolved

    if cli_bin in ("agy", "agy.exe"):
        gemini_bin = Path.home() / ".gemini" / "bin"
        for candidate_name in ("agy.exe", "agy", "agy.cmd"):
            candidate = gemini_bin / candidate_name
            if candidate.is_file():
                return str(candidate)

    raise RuntimeError(
        f"Antigravity CLI executable '{cli_bin}' was not found on PATH. "
        "Install Antigravity CLI (`agy`) and authenticate with `agy login`, "
        "or set ANTIGRAVITY_CLI_BIN / LLM_PROVIDER=ollama."
    )


def format_chat_prompt(system_prompt: str, user_prompt: str) -> str:
    """Combine system and user instructions for single-prompt CLI execution."""
    sys_clean = system_prompt.strip()
    usr_clean = user_prompt.strip()
    if sys_clean and usr_clean:
        return f"System Instructions:\n{sys_clean}\n\nUser Request:\n{usr_clean}"
    return usr_clean or sys_clean


async def _terminate_process(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=2.0)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()


class AntigravityCliTextGenerator:
    """Async text generator delegating LLM calls to `agy -p` headless mode."""

    def __init__(
        self,
        *,
        cli_bin: str = "agy",
        model_name: str = "gemini-4-hydrogen",
        timeout_seconds: float = 120.0,
        custom_fn: LlmCallFn | None = None,
    ) -> None:
        self.cli_bin = cli_bin
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.custom_fn = custom_fn

    def _build_args(self, prompt: str) -> tuple[str, list[str]]:
        exe = resolve_agy_executable(self.cli_bin)
        args = ["-p", prompt, "--disable-slash-commands", "--output-format", "text"]
        if self.model_name.strip():
            args.extend(["--model", self.model_name.strip()])
        return exe, args

    async def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Run `agy -p` non-interactively and return generated Markdown text."""
        if self.custom_fn is not None:
            return await self.custom_fn(system_prompt, user_prompt)

        exe, args = self._build_args(format_chat_prompt(system_prompt, user_prompt))
        proc = await asyncio.create_subprocess_exec(
            exe,
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=self.timeout_seconds
            )
        except TimeoutError as exc:
            await _terminate_process(proc)
            raise TimeoutError(
                f"Antigravity CLI timed out after {self.timeout_seconds}s"
            ) from exc

        if proc.returncode != 0:
            err_msg = stderr_b.decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"Antigravity CLI exited with status {proc.returncode}: "
                f"{err_msg or 'unknown error'}"
            )
        return stdout_b.decode("utf-8", errors="replace").strip()

    async def stream_generate(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        """Run `agy -p` and stream stdout text chunks incrementally."""
        if self.custom_fn is not None:
            text = await self.custom_fn(system_prompt, user_prompt)
            if text:
                yield text
            return

        exe, args = self._build_args(format_chat_prompt(system_prompt, user_prompt))
        proc = await asyncio.create_subprocess_exec(
            exe,
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert proc.stdout is not None
        assert proc.stderr is not None

        try:
            while True:
                chunk = await asyncio.wait_for(
                    proc.stdout.read(256), timeout=self.timeout_seconds
                )
                if not chunk:
                    break
                text = chunk.decode("utf-8", errors="replace")
                if text:
                    yield text

            stderr_b = await proc.stderr.read()
            returncode = await asyncio.wait_for(proc.wait(), timeout=5.0)
            if returncode != 0:
                err_msg = stderr_b.decode("utf-8", errors="replace").strip()
                raise RuntimeError(
                    f"Antigravity CLI exited with status {returncode}: "
                    f"{err_msg or 'unknown error'}"
                )
        except BaseException:
            await _terminate_process(proc)
            raise
