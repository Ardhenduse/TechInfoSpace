"""Headless Antigravity CLI (`agy -p`) LLM adapter keeping Ollama embeddings untouched."""

import asyncio
import codecs
import contextlib
import shutil
import subprocess
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any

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


def _terminate_sync_process(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    with contextlib.suppress(OSError):
        proc.terminate()
    try:
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            proc.kill()
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            proc.wait(timeout=2.0)


def _spawn_sync_process(exe: str, args: list[str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [exe, *args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _run_sync_generate(exe: str, args: list[str], timeout_seconds: float) -> str:
    """Execute `agy -p` synchronously via Popen (fallback for Windows SelectorEventLoop)."""
    proc = _spawn_sync_process(exe, args)
    try:
        stdout_b, stderr_b = proc.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        _terminate_sync_process(proc)
        with contextlib.suppress(OSError):
            proc.communicate()
        raise TimeoutError(f"Antigravity CLI timed out after {timeout_seconds}s") from exc

    if proc.returncode != 0:
        err_msg = stderr_b.decode("utf-8", errors="replace").strip()
        raise RuntimeError(
            f"Antigravity CLI exited with status {proc.returncode}: "
            f"{err_msg or 'unknown error'}"
        )
    return stdout_b.decode("utf-8", errors="replace").strip()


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
        try:
            proc = await asyncio.create_subprocess_exec(
                exe,
                *args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except NotImplementedError:
            # Windows SelectorEventLoop (e.g., uvicorn --reload) cannot spawn async subprocesses.
            return await asyncio.to_thread(_run_sync_generate, exe, args, self.timeout_seconds)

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

    async def _stream_generate_via_thread(self, exe: str, args: list[str]) -> AsyncIterator[str]:
        """Stream stdout from Popen in a worker thread when loop lacks subprocess support."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        stop_event = threading.Event()
        proc = await asyncio.to_thread(_spawn_sync_process, exe, args)

        def _push(kind: str, payload: Any) -> None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(queue.put_nowait, (kind, payload))

        def _reader() -> None:
            try:
                stdout = proc.stdout
                stderr = proc.stderr
                if stdout is not None:
                    read_fn = getattr(stdout, "read1", stdout.read)
                    while not stop_event.is_set():
                        chunk = read_fn(256)
                        if not chunk:
                            break
                        _push("chunk", chunk)
                stderr_b = stderr.read() if stderr is not None else b""
                returncode = proc.wait(timeout=5.0)
                _push("eof", (returncode, stderr_b))
            except Exception as exc:  # noqa: BLE001 - forward worker exception across thread boundary
                _push("exc", exc)

        thread = threading.Thread(target=_reader, daemon=True)
        thread.start()
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        try:
            while True:
                try:
                    kind, payload = await asyncio.wait_for(
                        queue.get(), timeout=self.timeout_seconds
                    )
                except TimeoutError as exc:
                    raise TimeoutError(
                        f"Antigravity CLI timed out after {self.timeout_seconds}s"
                    ) from exc

                if kind == "chunk":
                    text = decoder.decode(payload, final=False)
                    if text:
                        yield text
                elif kind == "eof":
                    tail = decoder.decode(b"", final=True)
                    if tail:
                        yield tail
                    returncode, stderr_b = payload
                    if returncode != 0:
                        err_msg = stderr_b.decode("utf-8", errors="replace").strip()
                        raise RuntimeError(
                            f"Antigravity CLI exited with status {returncode}: "
                            f"{err_msg or 'unknown error'}"
                        )
                    break
                elif kind == "exc":
                    raise payload
        finally:
            stop_event.set()
            _terminate_sync_process(proc)
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    with contextlib.suppress(OSError):
                        pipe.close()
            thread.join(timeout=1.0)

    async def stream_generate(self, system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
        """Run `agy -p` and stream stdout text chunks incrementally."""
        if self.custom_fn is not None:
            text = await self.custom_fn(system_prompt, user_prompt)
            if text:
                yield text
            return

        exe, args = self._build_args(format_chat_prompt(system_prompt, user_prompt))
        try:
            proc = await asyncio.create_subprocess_exec(
                exe,
                *args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except NotImplementedError:
            async for text in self._stream_generate_via_thread(exe, args):
                yield text
            return

        assert proc.stdout is not None
        assert proc.stderr is not None
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        proc.stdout.read(256), timeout=self.timeout_seconds
                    )
                except TimeoutError as exc:
                    raise TimeoutError(
                        f"Antigravity CLI timed out after {self.timeout_seconds}s"
                    ) from exc
                if not chunk:
                    break
                text = decoder.decode(chunk, final=False)
                if text:
                    yield text

            tail = decoder.decode(b"", final=True)
            if tail:
                yield tail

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
