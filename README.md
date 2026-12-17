# TechInfoSpace

**TechInfoSpace** is a locally hosted, enterprise-grade Confluence-style Knowledge Management & Wiki platform with an integrated **Rovo-inspired Agentic AI assistant**, powered by **PostgreSQL (`TechInfoSpaceDB`)**, **canonical local Markdown storage**, **ChromaDB**, and **local Ollama models (`gemma4:latest` & `embeddinggemma-2:latest`)**.

---

## Key Capabilities

- **Confluence Knowledge Base**: Hierarchical Workspaces, Spaces, nested Pages, immutable Version History & unified diffs, Optimistic Concurrency Control (OCC), inline/threaded Comments, Attachments, Templates, Notifications, and Workspace/Space/Page ACLs.
- **Brokerless PostgreSQL Outbox Pipeline**: No RabbitMQ or external broker required. Page mutations write atomically to PostgreSQL (`pages`, `page_versions`, `outbox_events`) and canonical Markdown files (`storage/`), and the AI engine worker drains `outbox_events` via `SELECT ... FOR UPDATE SKIP LOCKED`.
- **Hybrid RAG + Reranking**: Header-aware Markdown chunking -> cached `embeddinggemma-2:latest` vectors in ChromaDB + PostgreSQL full-text search -> Reciprocal Rank Fusion (RRF) & reranking -> ACL pre-filtering -> citation-backed `<document_chunk>` context assembly.
- **Rovo Multi-Agent Assistant**: Google ADK / local Ollama (`gemma4:latest`) coordinator + specialized agents (`KnowledgeAgent`, `PageAgent`, `DocumentationAgent`, `ResearchAgent`, `AdminAgent`) with SSE token streaming and human-in-the-loop action confirmations.
- **Modern Next.js 16 + Redux Toolkit UI**: Built in `frontend/tech-info-space-web/` with TypeScript, Tailwind CSS v4, `@mdxeditor/editor`, Redux Toolkit slices/thunks/selectors, Axios API client with silent JWT refresh, and Fetch-based SSE streaming.
- **Observability & Hardening**: Structured JSON logs with `X-Correlation-ID`, Prometheus `/metrics`, OpenTelemetry tracer setup, Grafana **TechInfoSpace Overview** dashboard, Redis/memory rate limiting, security headers, circuit breaker, and backup/restore scripts.

---

## Architecture Overview

```text
[Next.js 16 + Redux + Axios (frontend/tech-info-space-web)]
        │  REST (Axios) + SSE (fetch ReadableStream)
        ▼
[FastAPI Backend (backend/app)] ──► [PostgreSQL: TechInfoSpaceDB] + [storage/*.md]
        │                                    │
        │                                    │ outbox_events (FOR UPDATE SKIP LOCKED)
        ▼                                    ▼
[Redis Cache / Rate Limit]       [AI Engine Worker (ai-engine)]
                                     ├── Ollama: embeddinggemma-2:latest
                                     ├── ChromaDB Vector Store
                                     └── Rovo Agents (Ollama: gemma4:latest)
```

---

## Repository Structure

```text
TechInfoSpace/
├── frontend/tech-info-space-web/   # Next.js 16 + Redux Toolkit + Axios + Tailwind + Playwright E2E
├── backend/                        # FastAPI API, SQLAlchemy 2.0, Alembic migrations, security & metrics
├── ai-engine/                      # Chunking, Ollama embeddings, ChromaDB, hybrid RAG, ADK agents, outbox worker
├── storage/                        # Canonical Markdown files, attachments, exports
├── infrastructure/                 # Dockerfiles, postgres init.sql, redis.conf, Prometheus & Grafana configs
├── load-tests/                     # Locust benchmark suite (locustfile.py)
├── scripts/                        # Ollama model puller, DB bootstrap, backup & restore scripts
├── docs/                           # Complete architecture, API, RAG, agent, security, and setup docs
├── docker-compose.yml              # Full compose stack + monitoring/local-postgres/local-ollama profiles
├── .env.example                    # Environment configuration template
└── TODO.md                         # Master phased checklist
```

---

## Quick Start

1. Copy `.env.example` to `.env` and ensure PostgreSQL database `TechInfoSpaceDB` is available.
2. Pull Ollama models:
   ```powershell
   .\scripts\pull_ollama_models.ps1
   ```
3. See **[docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md)** for full split-process and Docker Compose instructions.

---

## Documentation Index

- **[docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md)** — Prerequisites, env setup, migrations, local run & Docker Compose
- **[docs/ANTIGRAVITY_LLM_SETUP.md](docs/ANTIGRAVITY_LLM_SETUP.md)** — Using Antigravity CLI (`agy`) & Google AI Pro models for LLMs with Ollama embeddings
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — System boundaries, storage invariants, and brokerless outbox flow
- **[docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md)** — PostgreSQL tables, indexes, and Alembic migrations (`0001`–`0004`)
- **[docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md)** — REST & SSE endpoints, auth flows, and error contracts
- **[docs/RAG_ARCHITECTURE.md](docs/RAG_ARCHITECTURE.md)** — Chunking, `embeddinggemma-2:latest`, ChromaDB, hybrid RRF, and evaluation
- **[docs/AGENT_ARCHITECTURE.md](docs/AGENT_ARCHITECTURE.md)** — Multi-agent design (`gemma4:latest`), tools, and human confirmations
- **[docs/SECURITY.md](docs/SECURITY.md)** — Argon2id, JWT refresh families, RBAC/ACL, pre-LLM filtering, rate limits
- **[docs/PERFORMANCE_TESTING.md](docs/PERFORMANCE_TESTING.md)** — Locust load-test methodology (`1k`–`1m` profiles) & benchmark template
