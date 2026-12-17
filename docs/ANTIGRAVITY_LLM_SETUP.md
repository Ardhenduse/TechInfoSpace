# TechInfoSpace — Antigravity CLI (`agy`) LLM Setup (With Ollama Embeddings)

TechInfoSpace decouples **vector embeddings** from **LLM text generation**, allowing you to call **Antigravity CLI (`agy`)** models under your **Google AI Pro** plan while keeping **all RAG embeddings and ChromaDB indexing on local Ollama (`embeddinggemma-2:latest`)**.

---

## 1. Architecture Split: What Uses `agy` vs Ollama

| Capability | Provider Setting | Model / Engine Used | Code Path |
| :--- | :--- | :--- | :--- |
| **Document & Query Embeddings** | Always Ollama | `OLLAMA_EMBED_MODEL=embeddinggemma-2:latest` | [`OllamaEmbeddingProvider`](../ai-engine/ai_engine/embeddings/ollama_provider.py), [`search_service.py`](../backend/app/services/search_service.py), [`outbox_worker.py`](../ai-engine/ai_engine/workers/outbox_worker.py) |
| **Rovo AI Chat (SSE Streaming)** | `LLM_PROVIDER=antigravity_cli` (or `ollama`) | `ANTIGRAVITY_MODEL` via `agy -p` (or `OLLAMA_LLM_MODEL`) | [`RovoOrchestrator`](../ai-engine/ai_engine/agents/coordinator.py), [`rovo_service.py`](../backend/app/services/rovo_service.py) |
| **Summarize, Draft, Edit Assist, Workflows** | `LLM_PROVIDER=antigravity_cli` (or `ollama`) | `ANTIGRAVITY_MODEL` via `agy -p` (or `OLLAMA_LLM_MODEL`) | [`AntigravityCliTextGenerator`](../ai-engine/ai_engine/agents/antigravity_cli.py), [`workflows.py`](../ai-engine/ai_engine/agents/workflows.py), [`rovo_assist_service.py`](../backend/app/services/rovo_assist_service.py) |

> **Why embeddings stay on Ollama**: Vector dimensionality and ChromaDB collections depend on `embeddinggemma-2:latest`. Leaving embeddings untouched ensures existing indexed chunks and hybrid search continue working without re-indexing.

---

## 2. Authentication: Google AI Pro (`agy` CLI vs Python SDK)

- **Antigravity CLI (`agy`)**: Supports personal **Google AI Pro** OAuth sign-in. Once signed in interactively via `agy`, headless invocations (`agy -p "<prompt>" --model <model> --output-format text`) reuse your cached OAuth session.
- **Antigravity Python SDK (`google-antigravity`)**: Requires programmatic credentials (`GEMINI_API_KEY` or Vertex AI ADC) rather than consumer Google AI Pro OAuth login, which is why TechInfoSpace invokes `agy -p` directly when using a Google AI Pro subscription.

---

## 3. Prerequisites & One-Time Setup

1. **Install Antigravity CLI (`agy`)** and confirm it is on your `PATH`:
   ```powershell
   agy --help
   ```
2. **Sign in once interactively** with your Google AI Pro account:
   ```powershell
   agy
   ```
   Follow the **Continue with Google** sign-in prompt, then exit (`/exit` or `Ctrl+D Ctrl+D`).
3. **Verify headless CLI execution**:
   ```powershell
   agy -p "Reply with OK." --model gemini-4-hydrogen --output-format text
   ```
4. **Ensure Ollama embeddings are available**:
   ```powershell
   ollama pull embeddinggemma-2:latest
   ```

---

## 4. Environment Configuration (`.env`)

Update [`.env`](../.env) (see [`.env.example`](../.env.example) for defaults):

```env
# --- LLM & Embeddings ---
# Keep embeddings on Ollama (`embeddinggemma-2:latest`).
LLM_PROVIDER=antigravity_cli
ANTIGRAVITY_CLI_BIN=agy
# Google AI Pro options: gemini-4-hydrogen | gemini-4-neon | gemini-4-carbon
ANTIGRAVITY_MODEL=gemini-4-hydrogen
ANTIGRAVITY_TIMEOUT_SECONDS=120

OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_LLM_MODEL=gemma4:latest
OLLAMA_EMBED_MODEL=embeddinggemma-2:latest
```

Restart the backend (`uvicorn app.main:app ...`) or run `.\scripts\start_all.ps1` after changing `.env`.

### Available Configuration Keys

| Env Variable | Default | Description |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `ollama` | `ollama` (uses `OLLAMA_LLM_MODEL`) or `antigravity_cli` (uses `agy -p`) |
| `ANTIGRAVITY_CLI_BIN` | `agy` | Executable name or full path resolved via `shutil.which()` |
| `ANTIGRAVITY_MODEL` | `gemini-4-hydrogen` | Passed to `agy --model` (e.g., `gemini-4-hydrogen`, `gemini-4-neon`, `gemini-4-carbon`) |
| `ANTIGRAVITY_TIMEOUT_SECONDS` | `120` | Subprocess timeout in seconds before terminating `agy` |

---

## 5. How Security, ACLs, and Citations Work with `agy`

When `LLM_PROVIDER=antigravity_cli`:
1. [`RovoOrchestrator._stream_via_antigravity_cli`](../ai-engine/ai_engine/agents/coordinator.py) fetches context only through `build_rovo_tools(ctx)` (`hybrid_search` and `get_page`), which invokes [`BackendRovoAdapter`](../backend/app/services/rovo_service.py) with server-side workspace, space, and page ACL enforcement.
2. Retrieved excerpts are wrapped inside `<document_chunk page_id="..." title="..." section="..." version="..." url="...">...</document_chunk>` boundaries and passed to `agy -p` as untrusted data.
3. `AntigravityCliTextGenerator.stream_generate()` streams stdout chunks as SSE `token` events, runs `validate_citations()` against authorized page IDs, emits `done`, and persists `model_name="antigravity:<ANTIGRAVITY_MODEL>"` in `rovo_messages`.

---

## 6. Operational Notes & Troubleshooting

- **`Antigravity CLI executable 'agy' was not found on PATH`**: Install the CLI or set `ANTIGRAVITY_CLI_BIN` in `.env` to the full path of `agy.exe` / `agy.cmd`.
- **Running inside Docker Compose**: The backend container does not include your host user OAuth session for `agy`. Use local split-process mode (`.\scripts\start_all.ps1`) when running with `LLM_PROVIDER=antigravity_cli`.
- **Pro Plan Quotas / Switching Back**: Consumer Google AI Pro accounts have rolling 5-hour and weekly usage quotas. Switch `LLM_PROVIDER=ollama` in `.env` anytime to fall back to local `gemma4:latest`.
