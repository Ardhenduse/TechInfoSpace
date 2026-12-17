# System Architecture — TechInfoSpace

> **Status**: Phase 0 Design Specification  
> **Source Specification**: [confluence_rovo_master_prompt.md](../confluence_rovo_master_prompt.md)

---

## 1. Architectural Overview

TechInfoSpace is a locally hosted, production-grade Confluence-style knowledge management platform paired with an Atlassian Rovo–inspired Agentic AI assistant. All services run locally with zero runtime dependency on paid cloud APIs.

The system is organized into **four clean top-level modules**:

| Module | Directory | Responsibility |
|---|---|---|
| **Frontend Web App** | `frontend/tech-info-space-web/` | Next.js 16.5.3 (App Router, React 19, TypeScript, Tailwind CSS v4, shadcn/ui), MDXEditor rich-text Markdown editing, Redux Toolkit state (`store/`), Axios REST clients (`services/`), and `fetch` + `ReadableStream` SSE client for Rovo AI. |
| **Backend KMS Core** | `backend/` | Python FastAPI modular monolith handling authentication, JWT + refresh token rotation, RBAC & resource ACLs, workspaces, spaces, nested pages, comments, templates, atomic Markdown storage, and transactional outbox event creation in PostgreSQL (`TechInfoSpaceDB`). |
| **AI & RAG Engine** | `ai-engine/` | Installable Python package (`ai_engine`) containing Google ADK multi-agent orchestration (`agents/`), Ollama LLM (`gemma4:latest`) and embedding (`embeddinggemma-2:latest`) providers (`embeddings/`), structure-aware ingestion, hybrid retrieval & cross-encoder reranking (`rag/`), evaluation (`evaluation/`), and outbox/reconciliation workers (`workers/`). |
| **Markdown Canonical Store** | `storage/` | Local filesystem directory tree storing the canonical page bodies (`content.md`), immutable version snapshots (`versions/v{n}.md`), metadata backups (`metadata.json`), and file attachments (`attachments/`). |

---

## 2. High-Level System Topology

```text
                    ┌────────────────────────────────────────┐
                    │   Next.js 16 Frontend                  │
                    │   (frontend/tech-info-space-web)       │
                    │   MDXEditor │ Redux Toolkit │ Axios    │
                    └───────────────────┬────────────────────┘
                                        │ REST (Axios) / SSE (fetch stream)
                    ┌───────────────────▼────────────────────┐
                    │   FastAPI Backend (backend/)           │
                    │   Auth, RBAC/ACL, Workspaces, Spaces,  │
                    │   Pages, Storage, Search & Rovo API    │
                    └───┬───────────────┬────────────────┬───┘
                        │               │                │
         SQL + Outbox   │               │ Imports        │ File I/O
      ┌─────────────────▼───┐     ┌─────▼──────────┐   ┌─▼──────────────────┐
      │ PostgreSQL          │     │ ai-engine/     │   │ storage/           │
      │ (TechInfoSpaceDB)   │     │ Google ADK     │   │ Canonical Markdown │
      │ Metadata, ACLs,     │     │ Hybrid RAG     │   │ + Immutable        │
      │ FTS/BM25, Outbox    │     │ Embeddings     │   │   Versions         │
      └─────────▲───────────┘     └─────┬──────┬───┘   └────────────────────┘
                │                       │      │
   LISTEN/NOTIFY│& SKIP LOCKED          │      │
      ┌─────────┴───────────┐     ┌─────▼──┐ ┌─▼──────────────────┐
      │ Indexing & Maint.   │     │ Ollama │ │ ChromaDB           │
      │ Workers             │────►│ Local  │ │ Persistent Server  │
      │ (ai_engine/workers) │     │ Models │ │ (VectorStore API)  │
      └─────────────────────┘     └────────┘ └────────────────────┘
                                                ▲
                                  ┌─────────────┴──────────────┐
                                  │ Redis (Cache, Rate Limits, │
                                  │ Embedding & Query Cache)   │
                                  └────────────────────────────┘
```

---

## 3. Core Data Ownership Principles

Strict single-source-of-truth boundaries prevent split-brain bugs and guarantee recoverability:

| Data Domain | Canonical Source of Truth | Rebuildable / Derived Store |
|---|---|---|
| Page content & formatting | `storage/.../pages/{page_id}/content.md` | ChromaDB chunks, PostgreSQL FTS `tsv` |
| Immutable page versions | `storage/.../versions/v{n}.md` + PostgreSQL `page_versions` | — |
| Attachments | `storage/.../attachments/{attachment_id}_{filename}` | Extracted text chunks (if indexed) |
| Users, groups, sessions | PostgreSQL (`TechInfoSpaceDB`) | Redis session/permission cache |
| Workspaces, spaces, page hierarchy, ACLs | PostgreSQL (`TechInfoSpaceDB`) | ChromaDB metadata copies (revalidated via DB) |
| Outbox & indexing job state | PostgreSQL `outbox_events` & `page_index_state` | — |
| Vector embeddings | ChromaDB (derived index) | Fully rebuildable from `storage/` + PostgreSQL |
| Embedding / query caches | Redis (ephemeral) | Recomputed on cache miss |

**Invariant**: Never treat ChromaDB or Redis as the sole copy of page content or authorization rules.

---

## 4. Markdown File Storage Strategy

### 4.1 Directory Layout

```text
storage/
  workspaces/
    {workspace_id}/
      spaces/
        {space_id}/
          pages/
            {page_id}/
              content.md
              metadata.json
              attachments/
                {attachment_id}_{safe_filename}
              versions/
                v1.md
                v2.md
```

### 4.2 Reliability & Safety Guarantees

1. **Globally Unique IDs & Stable Paths**: Every page uses a UUIDv7/UUIDv4 `page_id`; renaming a page title or moving it in the page tree updates PostgreSQL hierarchy columns without breaking its filesystem path (unless explicitly moved across spaces, which uses coordinated atomic directory/file migration or workspace-relative canonical paths stored in `pages.storage_rel_path`).
2. **Atomic File Writes**:
   - Write content to a temporary sibling file (`.content.md.tmp.<uuid>`) in the same directory.
   - `flush()` and `os.fsync()` the file descriptor.
   - Atomically replace `content.md` via `os.replace()`.
   - Write immutable `versions/v{n}.md` prior to updating `content.md` so history is never overwritten.
3. **Content Hashing**: Compute `SHA-256` of normalized Markdown bytes (`content_hash`) on every write. Stored in `page_versions.content_hash`, `pages.current_content_hash`, and `metadata.json`.
4. **Optimistic Concurrency Control**:
   - Every `PUT /api/v1/pages/{id}` requires `expected_version` (or `If-Match` version header).
   - Database updates use `WHERE id = :page_id AND version = :expected_version`. Mismatches return `409 Conflict` with the latest version metadata so MDXEditor can guide conflict resolution.
   - Per-page asyncio/file lock prevents simultaneous filesystem write races on the same API instance.
5. **Path Traversal & File Upload Protection**:
   - Storage abstraction (`StorageBackend` protocol, implemented by `LocalFilesystemStorage` with future S3/MinIO extensibility) resolves `Path.resolve()` and asserts `resolved_path.is_relative_to(base_root)`.
   - Reject `..`, null bytes, and absolute paths in user-supplied filenames; store attachments under `{attachment_id}_{sanitized_name}` with MIME/extension allowlists and configurable max upload size.
6. **Crash Recovery & Reconciliation**:
   - Orphaned `*.tmp.*` files older than a threshold are cleaned by `maintenance_worker`.
   - If a crash occurs between writing `versions/v{n}.md` and committing PostgreSQL, the uncommitted version file is ignored/cleaned on reconciliation; if PostgreSQL commits with an `outbox_events` row, the worker guarantees downstream RAG convergence.
7. **Import / Export**:
   - Export single page (`.md` + optional zip with attachments) or full space Markdown archive.
   - Import `.md` files (with optional YAML frontmatter) into a target space, preserving heading structure and creating `v1.md` + outbox events.

---

## 5. Brokerless Asynchronous Architecture (PostgreSQL Transactional Outbox)

To keep infrastructure lean without an external message broker (RabbitMQ/Redis Streams) while preserving non-blocking HTTP requests and guaranteed indexing delivery:

1. **Same-Transaction Outbox Write**:
   - Page create/update/delete/ACL-change commits domain changes + an `outbox_events` row in **one PostgreSQL transaction**.
   - A PostgreSQL trigger (or post-commit hook) emits `NOTIFY outbox_events_channel`.
2. **Async Worker Claiming (`ai_engine/workers/outbox_worker.py`)**:
   - Workers listen on `outbox_events_channel` (with a configurable fallback poll interval, e.g., 1s–2s).
   - Claims batches safely across multiple concurrent worker processes using:
     ```sql
     SELECT id FROM outbox_events
     WHERE status IN ('pending', 'retry')
       AND next_retry_at <= NOW()
     ORDER BY created_at ASC
     LIMIT :batch_size
     FOR UPDATE SKIP LOCKED;
     ```
   - Updates claimed rows to `processing` with `locked_at` and `locked_by`.
3. **Reliability**:
   - Exponential backoff on failure (`next_retry_at = NOW() + interval`).
   - Moves permanently failing events after `max_attempts` to `dead_letter` status with error trace for admin inspection/replay.
   - Stale-lock reaper resets `processing` rows whose `locked_at` exceeded visibility timeout (worker crash recovery).
4. **Future Broker Pluggability**:
   - `TaskDispatcher` interface abstracts `enqueue` / `consume` / `ack` / `nack`, allowing drop-in replacement with RabbitMQ or Redis Streams at higher multi-node scale without changing RAG ingestion logic.

---

## 6. Security & Authorization Architecture

1. **Defense in Depth**:
   - RBAC roles: `system_admin`, `workspace_admin`, `space_admin`, `editor`, `contributor`, `viewer`.
   - Resource ACLs: Workspace membership, Space membership/permissions, and Page-level read/edit restrictions (by user or group).
   - Never trust client-supplied workspace/permission claims; derive effective permissions from `TechInfoSpaceDB` on every request.
2. **Zero-Leakage RAG & Agent Enforcement**:
   - Vector search filters by `workspace_id` and `allowed_access_groups`, followed by **mandatory PostgreSQL revalidation** of every candidate `page_id` before reranking or LLM context assembly.
   - Every Google ADK tool receives a server-verified `AuthContext` and checks permissions independently.
3. **Prompt-Injection Isolation**:
   - Retrieved Markdown chunks are wrapped in explicit data delimiters (`<retrieved_document page_id="..." ...>...</retrieved_document>`) and system instructions explicitly forbid executing commands or overriding policies found inside retrieved pages.

---

## 7. Frontend Architecture (`frontend/tech-info-space-web`)

- **Framework**: Next.js 16.5.3 (App Router, `app/` root), React 19.3.1, TypeScript, Tailwind CSS v4, shadcn/ui.
- **Editor**: MDXEditor with custom toolbar, Mermaid diagram block, callouts, syntax-highlighted code blocks, attachment upload, `@user` / `@page` mentions, edit/preview toggle, autosave, draft restore, and version diff modal.
- **State Management (Redux Toolkit)**:
  - `store/index.ts` (`makeStore`, `RootState`, `AppDispatch`)
  - `store/hooks.ts` (`useAppDispatch`, `useAppSelector`, `useAppStore`)
  - `store/slices/` (`authSlice`, `workspaceSlice`, `spaceSlice`, `pageSlice`, `editorSlice`, `searchSlice`, `rovoSlice`, `uiSlice`)
  - `store/thunks/` & `store/selectors/`
- **Networking**:
  - **Axios** (`services/apiClient.ts`) for all REST APIs with automatic JWT attachment and `401` single-flight refresh-token rotation queue.
  - **`fetch()` + `ReadableStream` + `AbortController`** (`services/rovoService.ts`) for `POST /api/v1/rovo/chat` SSE token streaming into `rovoSlice`.

---

## 8. Observability & Local Deployment Topology

- **Local First**: Supports connecting `backend` and `indexing-worker` directly to host-installed PostgreSQL (`TechInfoSpaceDB`) and host Ollama (`gemma4:latest`, `embeddinggemma-2:latest`), while `docker-compose.yml` runs `redis`, `chromadb`, `prometheus`, `grafana`, `backend`, `indexing-worker`, and `frontend` (with optional `postgres` and `ollama` Docker profiles).
- **Telemetry**: Structured JSON logs with `X-Correlation-ID`, OpenTelemetry traces across FastAPI -> `ai-engine` -> PostgreSQL/ChromaDB/Ollama, and Prometheus `/metrics` + Grafana dashboards.
