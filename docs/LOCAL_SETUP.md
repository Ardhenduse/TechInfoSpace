# TechInfoSpace — Local Setup Guide

This guide covers running **TechInfoSpace** locally on Windows/macOS/Linux using your host PostgreSQL database (`TechInfoSpaceDB`), local Ollama models (`gemma4:latest` and `embeddinggemma-2:latest`), Redis, ChromaDB, FastAPI backend, outbox worker, and Next.js frontend.

---

## 1. Prerequisites

| Component | Recommended Version / Detail | Purpose |
| :--- | :--- | :--- |
| Python | 3.12+ (verified on 3.13) | FastAPI backend & AI engine |
| Node.js & npm | Node 20+ / npm 10+ | Next.js frontend (`frontend/tech-info-space-web`) |
| PostgreSQL | 16+ with DB `TechInfoSpaceDB` + `vector` extension | System of record, transactional outbox, and secondary `pgvector` RAG store |
| Qdrant | Primary vector DB (`http://localhost:6333`, gRPC `6334`) | Primary dense vector store & semantic search (`VECTOR_STORE_PROVIDER=qdrant`) |
| Ollama | Local server (`http://localhost:11434`) | `gemma4:latest` (LLM) & `embeddinggemma-2:latest` (embeddings) |
| Docling Server | `hwdsl2/docling-server:latest` (`http://localhost:5001`) | HTTP PDF/DOCX/PPTX/XLSX/OCR document-to-Markdown parser |
| Redis | Optional (`redis://localhost:6379/0`) | Optional distributed rate limiting & embedding cache (falls back to in-memory when `REDIS_URL` is empty) |
| Antigravity CLI (`agy`) | Optional (`LLM_PROVIDER=antigravity_cli`) | Optional Google AI Pro LLM calling (`gemini-4-hydrogen` / `neon` / `carbon`) keeping Ollama embeddings untouched — see [ANTIGRAVITY_LLM_SETUP.md](ANTIGRAVITY_LLM_SETUP.md) |
| ChromaDB | Optional (`--profile chroma`, `http://localhost:8001`) | Optional external vector store when `VECTOR_STORE_PROVIDER=chroma` |
| Docker Desktop | Optional (for Redis, ChromaDB, Prometheus/Grafana, or full compose) | Container orchestration |

---

## 2. Environment Configuration

Copy `.env.example` to `.env` at the repository root and update secrets/credentials as needed:

```powershell
Copy-Item .env.example .env
```

Key environment variables (defined in `.env.example` and `backend/app/core/config.py`):
- `POSTGRES_DB=TechInfoSpaceDB`
- `DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/TechInfoSpaceDB`
- `OLLAMA_BASE_URL=http://localhost:11434`
- `LLM_PROVIDER=ollama` (`ollama` | `antigravity_cli` — keep `OLLAMA_EMBED_MODEL=embeddinggemma-2:latest` on Ollama even when switching LLM generation to `antigravity_cli`; see [ANTIGRAVITY_LLM_SETUP.md](ANTIGRAVITY_LLM_SETUP.md))
- `ANTIGRAVITY_CLI_BIN=agy` / `ANTIGRAVITY_MODEL=gemini-4-hydrogen` (or `gemini-4-neon`, `gemini-4-carbon`)
- `OLLAMA_LLM_MODEL=gemma4:latest`
- `OLLAMA_EMBED_MODEL=embeddinggemma-2:latest`
- `REDIS_URL=` (optional; leave empty to use in-memory cache and rate limiting)
- `VECTOR_STORE_PROVIDER=qdrant` (`qdrant` primary | `pgvector` secondary in `TechInfoSpaceDB` | `chroma` optional)
- `QDRANT_HOST=localhost` / `QDRANT_PORT=6333` / `QDRANT_GRPC_PORT=6334` / `QDRANT_API_KEY=` / `QDRANT_PREFER_GRPC=false` / `QDRANT_URL=`
- `DOCLING_BASE_URL=http://localhost:5001` (`hwdsl2/docling-server:latest`)
- `CHROMA_HOST=localhost` / `CHROMA_PORT=8001` / `CHROMA_PERSIST_DIR=./infrastructure/chromadb/data` (only used when `VECTOR_STORE_PROVIDER=chroma`)
- `STORAGE_ROOT=./storage`
- `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1`

---

## 3. Prepare PostgreSQL (`TechInfoSpaceDB`) & Ollama Models

Ensure your local PostgreSQL instance is running and has database `TechInfoSpaceDB` created (or start the optional containerized profile if you do not have host PostgreSQL running).

Pull the configured Ollama models:

```powershell
.\scripts\pull_ollama_models.ps1
```

Or on Linux/macOS:

```bash
bash ./scripts/pull_ollama_models.sh
```

---

## 4. Python Virtual Environment & Migrations

Create and activate the root Python virtual environment and install both `backend` and `ai-engine` packages in editable mode:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ./ai-engine -e "./backend[dev]"
```

Run Alembic database migrations against `TechInfoSpaceDB` and bootstrap the initial system admin + workspace:

```powershell
cd backend
..\.venv\Scripts\alembic.exe upgrade head
cd ..
.\.venv\Scripts\python.exe scripts/init_db.py
```

---

## 5. Running Services Locally (Split Process Mode)

To launch all 3 applications (FastAPI backend, AI outbox worker, and Next.js frontend) as 3 tabs in one Windows Terminal window (with automatic separate-window fallback if `wt.exe` is missing):

```powershell
.\scripts\start_all.ps1
# Pass -WithDocling to start `hwdsl2/docling-server:latest` via Docker Compose first:
.\scripts\start_all.ps1 -WithDocling
```

Or start each service manually:

1. **Start Docling Server** (for PDF/Office document parsing):
   ```powershell
   docker compose up -d docling
   ```
2. **Start FastAPI Backend**:
   ```powershell
   cd backend
   ..\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
   ```
3. **Start Brokerless PostgreSQL Outbox Indexing Worker**:
   ```powershell
   .\.venv\Scripts\python.exe -m ai_engine.workers.outbox_worker
   ```
4. **Start Next.js Frontend (`frontend/tech-info-space-web`)**:
   ```powershell
   cd frontend\tech-info-space-web
   npm install --legacy-peer-deps
   npm run dev
   ```

Open `http://localhost:3000` in your browser. Backend Swagger docs are at `http://localhost:8000/docs`, and Prometheus metrics are exposed at `http://localhost:8000/metrics`.

---

## 6. Full Docker Compose Mode

When running containers against host PostgreSQL (`TechInfoSpaceDB`) and host Ollama, `docker-compose.yml` defaults `DOCKER_POSTGRES_HOST` to `host.docker.internal` and `DOCKER_OLLAMA_BASE_URL` to `http://host.docker.internal:11434`.

- **Core stack** (Qdrant, Docling, Backend, Indexing Worker, Frontend; add `--profile redis` and set `REDIS_URL=redis://localhost:6379/0` / `DOCKER_REDIS_URL=redis://redis:6379/0` if enabling Redis):
  ```powershell
  docker compose up -d --build
  ```
- **With Prometheus + Grafana** (Grafana on `http://localhost:3001`, Prometheus on `http://localhost:9090`):
  ```powershell
  docker compose --profile monitoring up -d --build
  ```
- **Optional containerized PostgreSQL / Ollama** (if not using host instances):
  ```powershell
  docker compose --profile local-postgres --profile local-ollama up -d --build
  ```

---

## 7. Backup & Restore

Backup and restore scripts cover PostgreSQL (`TechInfoSpaceDB`), canonical Markdown storage (`storage/`), and ChromaDB data (`infrastructure/chromadb/data`):

```powershell
.\scripts\backup.ps1
# Restore from a timestamped backup directory:
.\scripts\restore.ps1 -BackupDir ".\backups\<timestamp>"
```

Linux/macOS equivalents: `scripts/backup.sh` and `scripts/restore.sh`.
