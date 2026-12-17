# TechInfoSpace — Implementation TODO & Progress Tracker

Master checklist aligned with [implementation_plan.md](file:///C:/Users/ardhendu/.gemini/antigravity/brain/b66aa585-6dde-487c-a4a2-baef704c48aa/implementation_plan.md) and [confluence_rovo_master_prompt.md](./confluence_rovo_master_prompt.md).

**Environment Defaults**:
- PostgreSQL Database: `TechInfoSpaceDB` (also hosts `outbox_events` worker queue — no message broker)
- Ollama Chat LLM: `gemma4:latest`
- Ollama Embeddings: `embeddinggemma-2:latest`
- Frontend: `frontend/tech-info-space-web/` (Next.js 16.5.3, React 19, Tailwind v4, shadcn/ui, MDXEditor, Redux Toolkit, Axios)

---

## Phase 0: Pre-Implementation Design Specifications
- [x] Inspect repository & existing Next.js project (`frontend/tech-info-space-web`)
- [x] Create `docs/ARCHITECTURE.md`
- [x] Create `docs/DATABASE_SCHEMA.md`
- [x] Create `docs/RAG_ARCHITECTURE.md`
- [x] Create `docs/AGENT_ARCHITECTURE.md`
- [x] Create `docs/API_DOCUMENTATION.md`
- [x] Create `TODO.md`

## Phase 1: Project Foundation, Infrastructure & Authentication
- [x] Scaffold `backend/`, `ai-engine/`, `storage/`, `infrastructure/`, `load-tests/`, `scripts/`
- [x] Configure `.env.example`, `docker-compose.yml` (local `TechInfoSpaceDB` & `ollama` support + `redis`, `chromadb`, `backend`, `indexing-worker`, `frontend`, monitoring, optional profiles)
- [x] Create `scripts/pull_ollama_models.ps1` & `scripts/init_db.py`
- [x] Configure SQLAlchemy 2.0 async engine + Alembic migrations for `TechInfoSpaceDB` (offline SQL verified; run `alembic upgrade head` once PostgreSQL is running)
- [x] Implement initial Auth & RBAC (`users`, `refresh_tokens`, Argon2id hashing, JWT + refresh token rotation, session management, 6 roles)
- [x] Implement `/api/v1/auth/*`, `/api/v1/users/*`, `/api/v1/admin/health`
- [x] Configure `frontend/tech-info-space-web/`: install Redux Toolkit, React-Redux, Axios, Tailwind UI primitives, Lucide icons, Vitest
- [x] Build Redux `store/` (`index.ts`, `hooks.ts`, `rootReducer.ts`, `slices/{authSlice,adminSlice,uiSlice}.ts`, `thunks/{authThunks,adminThunks}.ts`, `selectors/`) & `providers/StoreProvider.tsx`
- [x] Build Axios `services/apiClient.ts` (JWT & single-flight refresh-token interceptors) + `services/authService.ts` + `services/adminService.ts`
- [x] Build Login, Register, Dashboard shell, dark/light theme, error boundaries, loading skeletons
- [x] Verify Phase 1 (Pytest 5/5 passed, Ruff 0 errors, Vitest 2/2 passed, ESLint 0 errors, `next build` passed, Alembic SQL verified)

## Phase 2: Confluence Core & Markdown File Storage
- [x] Implement `backend/app/storage/` (`LocalFilesystemStorage` behind `StorageBackend` protocol, atomic temp+fsync+replace writes, SHA-256 hashing, OCC, `versions/v{n}.md`, path-traversal guards, crash recovery, import/export)
- [x] Implement Workspaces, Members, Groups, Spaces, Space Permissions APIs & Services
- [x] Implement Pages CRUD, parent-child tree (`path`/`depth`), move/copy/duplicate, templates, labels, drafts/publish/archive, page-level restrictions, attachments, comments, audit logging
- [x] Implement `outbox_events` transactional writer + PostgreSQL `NOTIFY` trigger (`0002_confluence_core_and_outbox.py`)
- [x] Build Redux slices/thunks (`workspaceSlice`, `spaceSlice`, `pageSlice`, `editorSlice`) & Axios services (`workspaceService`, `spaceService`, `pageService`, `notificationService`)
- [x] Integrate MDXEditor & Mermaid Markdown viewer in `frontend/tech-info-space-web/` (edit/preview, headings, tables, syntax code blocks, Mermaid, callouts, attachments, autosave, publish, draft restore, version diff viewer)
- [x] Build Confluence/Notion UI shell (collapsible sidebar, workspace selector, expandable page tree, breadcrumbs, page viewer, comments, templates, notifications)
- [x] Verify Phase 2 (Pytest 9/9 passed, Ruff 0 errors, Vitest 4/4 passed, ESLint 0 errors, `next build` passed; Playwright E2E queued with live stack)

## Phase 3: RAG Foundation (Outbox Workers, Ingestion & Semantic Search)
- [x] Implement `ai_engine/workers/outbox_worker.py` (`SKIP LOCKED` + `LISTEN/NOTIFY`, retries, backoff, dead-letter) behind `TaskDispatcher` interface
- [x] Implement Markdown AST parser, content normalizer, metadata extractor, and structure-aware semantic chunker (500–800 tokens, 80–120 overlap)
- [x] Implement `EmbeddingProvider` (`OllamaEmbeddingProvider` using `embeddinggemma-2:latest`, Redis embedding cache, model version tracking)
- [x] Implement `VectorStore` interface + ChromaDB persistent server adapter with full ACL/version/hierarchy metadata
- [x] Implement initial `/api/v1/search` semantic retrieval, `/api/v1/indexing/*`, `/api/v1/admin/queues` with mandatory PostgreSQL ACL check + search UI (`searchSlice` + `searchService`)
- [x] Verify Phase 3 (`ai-engine` Pytest 4/4 passed, `backend` Pytest 10/10 passed, Ruff 0 errors, Vitest 4/4 passed, ESLint 0 errors, `next build` passed)

## Phase 4: Advanced RAG, Hybrid Retrieval & Evaluation
- [x] Implement `page_search_documents` PostgreSQL FTS (`tsvector` + GIN) & BM25 keyword retriever (`keyword_retriever.py`)
- [x] Implement query classification, query rewriting, parallel dense+FTS/BM25 retrieval, and RRF fusion (`query_processor.py`, `hybrid_retriever.py`)
- [x] Implement mandatory PostgreSQL ACL revalidation + permission-aware Redis query cache (epoch invalidation)
- [x] Implement local cross-encoder reranker (`reranker.py`) & context assembly with prompt-injection delimiters + strict citations (`context_builder.py`)
- [x] Implement deleted-page/stale-vector cleanup, reconciliation service (`reconciliation.py`), and blue-green `rag_index_versions` rebuild (`index_manager.py`, `/api/v1/admin/indexing/*`)
- [x] Build `ai_engine/evaluation/` golden datasets & automated metrics (`Recall@K`, `Precision@K`, `MRR`, `NDCG`, faithfulness, citation correctness, 0% unauthorized leakage)
- [x] Verify Phase 4 (`ai-engine` Pytest 5/5 passed, `backend` Pytest 10/10 passed, Ruff 0 errors, Vitest 4/4 passed, ESLint 0 errors, `next build` passed)

## Phase 5: Rovo Agentic AI (Google ADK + Ollama) & Chat UI
- [x] Integrate Google ADK (`google-adk 2.17.0` + `LiteLlm`) with local Ollama (`gemma4:latest`)
- [x] Implement 6 ADK agents (`RovoCoordinatorAgent`, `KnowledgeRetrievalAgent`, `PageManagementAgent`, `DocumentationAgent`, `ResearchAgent`, `AdministrationAgent`)
- [x] Implement 15 authorized ADK tools (`rovo_tools.py`) with per-tool ACL validation & human-in-the-loop confirmation tokens (`RovoPendingAction`) for writes/deletes
- [x] Implement `POST /api/v1/rovo/chat` SSE endpoint, `/api/v1/rovo/conversations/*`, `/api/v1/rovo/actions/{id}/confirm`, and `validate_citations`
- [x] Build `rovoSlice`, `rovoThunks`, `services/rovoService.ts` (`fetch` + `ReadableStream` + `AbortController` + Axios REST), right-side Rovo drawer & `/rovo` page (clickable citations, tool/agent activity, stop/regenerate/copy, confirmation cards)
- [x] Verify Phase 5 (`ai-engine` Pytest 7/7 passed, `backend` Pytest 11/11 passed, Ruff 0 errors, Vitest 6/6 passed, ESLint 0 errors, `next build` passed; Playwright E2E queued in Phase 7)

## Phase 6: Advanced Rovo Features & Knowledge Discovery
- [x] Implement AI page/multi-page/space summarization (`/api/v1/rovo/summarize`)
- [x] Implement AI Markdown draft generation (`/api/v1/rovo/generate-draft`) opening directly in MDXEditor
- [x] Implement inline AI page editing (`/api/v1/rovo/edit-assist`) with diff preview & explicit Apply confirmation
- [x] Implement Knowledge Discovery (`/api/v1/pages/{id}/related`, `/api/v1/workspaces/{id}/discovery`: outdated, duplicate, stub/gap, frequently referenced)
- [x] Implement multi-step Coordinator synthesis workflows (`/api/v1/rovo/workflows/run`)
- [x] Verify Phase 6 (`backend` Pytest 12/12 passed, `ai-engine` Pytest 7/7 passed, Ruff 0 errors, Vitest 6/6 passed, ESLint 0 errors, `next build` passed)

## Phase 7: Observability, Hardening, Load Testing & Documentation
- [x] Configure structured JSON logging with correlation IDs, OpenTelemetry tracing, Prometheus metrics, and Grafana dashboards
- [x] Security hardening (rate limiting, circuit breakers, upload validation, CORS, audit verification)
- [x] Create `scripts/backup.*` & `scripts/restore.*` for `TechInfoSpaceDB`, `storage/`, and ChromaDB
- [x] Implement Locust load-testing suites (`load-tests/`) scaling 1k -> 10k -> 100k -> 1M doc events & retrieval requests (ready to run against live stack; benchmark table template in `docs/PERFORMANCE_TESTING.md`)
- [x] Complete `README.md`, `docs/LOCAL_SETUP.md`, `docs/PERFORMANCE_TESTING.md`, `docs/SECURITY.md`
- [x] Local static/unit/integration verification (`ruff`, `backend` 15 pytest, `ai-engine` 7 pytest, Alembic `--sql`, Vitest 6 tests, ESLint, `next build`, Playwright test discovery); run live `docker compose up -d`, Locust, and Playwright against running servers per `docs/LOCAL_SETUP.md`
