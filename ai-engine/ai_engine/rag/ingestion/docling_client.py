"""HTTP client adapter for `hwdsl2/docling-server` (`docling-serve` API)."""

import asyncio
import time
from pathlib import Path
from typing import Any

import httpx

from ai_engine.rag.ingestion.markdown_parser import normalize_text

PLAIN_TEXT_EXTENSIONS = {".md", ".markdown", ".txt", ".json", ".yaml", ".yml", ".csv"}
DOCLING_BINARY_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".doc",
    ".pptx",
    ".ppt",
    ".xlsx",
    ".xls",
    ".html",
    ".htm",
    ".asciidoc",
    ".adoc",
    ".rtf",
    ".png",
    ".jpg",
    ".jpeg",
    ".tiff",
    ".tif",
    ".webp",
}
SUPPORTED_DOCUMENT_EXTENSIONS = PLAIN_TEXT_EXTENSIONS | DOCLING_BINARY_EXTENSIONS


def is_parseable_document(filename: str) -> bool:
    """Return True if the filename has a supported text or Docling document extension."""
    return Path(filename).suffix.lower() in SUPPORTED_DOCUMENT_EXTENSIONS


def _extract_markdown_from_payload(payload: dict[str, Any]) -> str:
    """Extract Markdown content cleanly across docling-serve JSON response variants."""
    doc = payload.get("document")
    if isinstance(doc, dict):
        for key in ("md_content", "markdown", "text_content"):
            val = doc.get(key)
            if isinstance(val, str) and val.strip():
                return normalize_text(val)

    for key in ("md_content", "markdown", "text_content"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return normalize_text(val)

    docs = payload.get("documents")
    if isinstance(docs, list) and docs:
        first = docs[0]
        if isinstance(first, dict):
            for key in ("md_content", "markdown", "text_content"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return normalize_text(val)
    return ""


class DoclingHttpParser:
    """Converts PDF, DOCX, PPTX, XLSX, HTML, and images to Markdown via docling-server."""

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:5001",
        timeout_seconds: float = 600.0,
        do_ocr: bool = True,
        api_key: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.do_ocr = do_ocr
        self.api_key = api_key

    async def health(self) -> bool:
        """Check whether the Docling server is reachable."""
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self.base_url}/health")
                return resp.status_code < 400
        except Exception:
            return False

    async def parse_bytes(
        self,
        *,
        filename: str,
        data: bytes,
        mime_type: str = "application/octet-stream",
    ) -> str:
        """Parse document bytes into normalized Markdown via local decode or Docling HTTP."""
        suffix = Path(filename).suffix.lower()
        if suffix in PLAIN_TEXT_EXTENSIONS:
            return normalize_text(data.decode("utf-8", errors="replace"))

        if suffix not in DOCLING_BINARY_EXTENSIONS:
            raise ValueError(
                f"Unsupported document extension for Docling parsing: {suffix or filename}"
            )

        headers: dict[str, str] = {"Accept": "application/json"}
        if self.api_key:
            headers["X-Api-Key"] = self.api_key

        form_files = {"files": (filename, data, mime_type or "application/octet-stream")}
        form_data = {"to_formats": "md", "do_ocr": str(self.do_ocr).lower()}
        payload: dict[str, Any] | None = None

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/v1/convert/file",
                    headers=headers,
                    files=form_files,
                    data=form_data,
                )
            except httpx.ReadTimeout:
                resp = None
            except httpx.RequestError as exc:
                raise RuntimeError(
                    f"Failed to reach Docling server at {self.base_url}/v1/convert/file: {exc}"
                ) from exc

            if resp is not None and resp.status_code != 504:
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"Docling server returned HTTP {resp.status_code}: {resp.text[:400]}"
                    )
                payload = resp.json()
            else:
                # Sync conversion hit DOCLING_SERVE_MAX_SYNC_WAIT (504) or client timeout;
                # fall back to Docling's async task API so large/OCR PDFs never time out.
                payload = await self._parse_via_async_task(
                    client=client,
                    headers=headers,
                    files=form_files,
                    data=form_data,
                    filename=filename,
                )

        markdown = _extract_markdown_from_payload(payload)
        if not markdown:
            raise RuntimeError(f"Docling server returned empty Markdown for '{filename}'.")
        return markdown

    async def _parse_via_async_task(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        files: dict[str, tuple[str, bytes, str]],
        data: dict[str, str],
        filename: str,
    ) -> dict[str, Any]:
        """Submit `/v1/convert/file/async`, poll task status, and fetch final result JSON."""
        try:
            submit_resp = await client.post(
                f"{self.base_url}/v1/convert/file/async",
                headers=headers,
                files=files,
                data=data,
            )
        except httpx.RequestError as exc:
            raise RuntimeError(
                f"Failed to reach Docling async endpoint at "
                f"{self.base_url}/v1/convert/file/async: {exc}"
            ) from exc

        if submit_resp.status_code >= 400:
            raise RuntimeError(
                f"Docling async submit returned HTTP {submit_resp.status_code}: "
                f"{submit_resp.text[:400]}"
            )
        task_info = submit_resp.json()
        task_id = task_info.get("task_id")
        if not task_id:
            raise RuntimeError(f"Docling async submit did not return task_id for '{filename}'.")

        deadline = time.monotonic() + max(self.timeout_seconds, 600.0)
        while True:
            if time.monotonic() > deadline:
                raise RuntimeError(
                    f"Docling async conversion timed out for '{filename}' (task_id={task_id})."
                )
            poll_resp = await client.get(
                f"{self.base_url}/v1/status/poll/{task_id}",
                headers=headers,
                params={"wait": 5},
            )
            if poll_resp.status_code >= 400:
                raise RuntimeError(
                    f"Docling status poll returned HTTP {poll_resp.status_code}: "
                    f"{poll_resp.text[:400]}"
                )
            status_payload = poll_resp.json()
            task_status = str(status_payload.get("task_status") or "").lower()
            if task_status in {"success", "partial_success"}:
                break
            if task_status in {"failure", "failed", "revoked", "skipped"}:
                err_detail = status_payload.get("error_message") or task_status
                raise RuntimeError(
                    f"Docling async conversion failed for '{filename}': {err_detail}"
                )
            await asyncio.sleep(1.0)

        result_resp = await client.get(
            f"{self.base_url}/v1/result/{task_id}",
            headers=headers,
        )
        if result_resp.status_code >= 400:
            raise RuntimeError(
                f"Docling result fetch returned HTTP {result_resp.status_code}: "
                f"{result_resp.text[:400]}"
            )
        return result_resp.json()

    async def parse_file(self, path: str | Path) -> str:
        """Read a local file and convert it to Markdown."""
        p = Path(path)
        data = await asyncio.to_thread(p.read_bytes)
        return await self.parse_bytes(filename=p.name, data=data)
