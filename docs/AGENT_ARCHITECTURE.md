# Agentic AI Architecture — Rovo (`ai-engine/ai_engine/agents`)

> **Status**: Phase 0 Design Specification  
> **Framework**: Google Agent Development Kit (Google ADK)  
> **Local LLM**: Ollama (`gemma4:latest`, configurable via `OLLAMA_LLM_MODEL`)

---

## 1. Multi-Agent Hierarchy (Google ADK)

TechInfoSpace uses a hub-and-spoke multi-agent architecture orchestrated by Google ADK:

```text
                        ┌─────────────────────────────┐
                        │   RovoCoordinatorAgent      │
                        │ Intent, Routing, Synthesis, │
                        │ Context & Citation Check    │
                        └──────────────┬──────────────┘
          ┌──────────────┬─────────────┼─────────────┬──────────────┐
          ▼              ▼             ▼             ▼              ▼
┌───────────────┐ ┌────────────┐ ┌───────────┐ ┌──────────┐ ┌─────────────┐
│ Knowledge     │ │ Page       │ │ Document- │ │ Research │ │ Admin-      │
│ Retrieval     │ │ Management │ │ ation     │ │ Agent    │ │ istration   │
│ Agent         │ │ Agent      │ │ Agent     │ │          │ │ Agent       │
└───────────────┘ └────────────┘ └───────────┘ └──────────┘ └─────────────┘
```

### Agent Responsibilities

| Agent | Role & Capabilities | Primary Tools |
|---|---|---|
| **1. RovoCoordinatorAgent** | Parses user intent, decides whether RAG is needed, delegates to one or more specialist agents, merges outputs, enforces grounded citations, and maintains conversation memory. | Sub-agent delegation |
| **2. KnowledgeRetrievalAgent** | Executes semantic, keyword, and hybrid RAG searches; fetches and reranks authorized chunks; returns verbatim source metadata. | `hybrid_search`, `semantic_search`, `search_pages`, `search_related_pages` |
| **3. PageManagementAgent** | Reads page metadata/history and executes authorized page creations, draft updates, moves, or deletions (gated by confirmation for writes/deletes). | `get_page`, `get_page_metadata`, `get_page_history`, `create_page`, `update_page`, `delete_page`, `list_spaces`, `list_workspace_pages` |
| **4. DocumentationAgent** | Drafts structured technical docs, API specs, architecture docs, meeting minutes, project plans, summaries, and inline section rewrites. | `get_page`, `summarize_page`, `create_page` (draft), `update_page` (proposed diff) |
| **5. ResearchAgent** | Performs multi-page cross-referencing, document comparison, contradiction detection, and consolidated research reports with citations. | `hybrid_search`, `get_page`, `compare_pages`, `search_related_pages` |
| **6. AdministrationAgent** | Audits workspace health: searches accessible spaces/users, verifies user permissions, identifies orphaned or stale pages, and compiles workspace reports. | `list_spaces`, `list_workspace_pages`, `get_user_permissions` |

---

## 2. Ollama Integration with Google ADK

- Configure Google ADK's LiteLLM/Ollama model adapter (`LiteLlm(model=f"ollama_chat/{settings.OLLAMA_LLM_MODEL}")` pointing to `OLLAMA_BASE_URL`, defaulting to `gemma4:latest`).
- Set deterministic low temperatures (`0.1–0.3`) for retrieval/tool-calling/research agents and slightly higher (`0.4–0.5`) for documentation drafting.
- Enforce tool-calling timeout budgets and fallback graceful messaging if local Ollama inference times out or is unavailable.

---

## 3. Authorized Tool Suite & Security Rules

Every ADK tool executes inside `ai-engine` with an injected, server-verified `ToolExecutionContext` (`user_id`, `workspace_id`, `correlation_id`, `db_session`)—**never** trusting user IDs or roles from model arguments.

### Tool Catalog

| Tool Name | Read / Write | Independent Auth Check |
|---|---|---|
| `search_pages(query, space_id?, limit?)` | Read | Filters by user's workspace/space/page ACLs in PostgreSQL |
| `semantic_search(query, space_id?, top_k?)` | Read | Pre-filtered ChromaDB + mandatory DB ACL revalidation |
| `hybrid_search(query, space_id?, top_k?)` | Read | Dense + FTS + RRF + DB ACL revalidation + rerank |
| `get_page(page_id)` | Read | Verifies `can_read(user, page_id)` |
| `get_page_metadata(page_id)` | Read | Verifies `can_read(user, page_id)` |
| `get_page_history(page_id, limit?)` | Read | Verifies `can_read(user, page_id)` |
| `list_spaces()` | Read | Returns only spaces accessible to `user` in `workspace_id` |
| `list_workspace_pages(space_id?, parent_id?)` | Read | Filters tree by `can_read` |
| `get_user_permissions(page_id?)` | Read | Returns effective permissions for current authenticated user (or workspace members if admin) |
| `summarize_page(page_id)` | Read | Verifies `can_read(user, page_id)` |
| `compare_pages(page_id_a, page_id_b)` | Read | Verifies `can_read` on **both** pages |
| `search_related_pages(page_id, top_k?)` | Read | Verifies `can_read(seed)` + ACL-filters neighbors |
| `create_page(space_id, title, content_md, parent_id?, as_draft=True)` | **Write** | Verifies `can_create_page(user, space_id)`; defaults to draft or requires user confirmation |
| `update_page(page_id, title?, content_md?, expected_version)` | **Write** | Verifies `can_edit(user, page_id)`; returns proposed diff & requires explicit confirmation before applying |
| `delete_page(page_id)` | **Destructive** | Verifies `can_delete(user, page_id)`; **always** pauses for explicit user confirmation token |

### Human-in-the-Loop Confirmation Protocol
For `update_page` (published edits) and `delete_page` (and optional `create_page` publish):
1. Tool validates authorization first; if unauthorized, returns `403 Forbidden` tool error.
2. If authorized, instead of mutating immediately, the agent emits an `action_confirmation_required` SSE payload containing a short-lived signed `confirmation_id`, action summary, and Markdown diff preview.
3. The frontend renders **Approve** / **Reject** controls; clicking **Approve** calls `POST /api/v1/rovo/actions/{confirmation_id}/confirm` to execute the mutation via `backend` services and record an `audit_logs` entry.

---

## 4. Citation Validation & Anti-Hallucination Policy

1. Every factual claim sourced from workspace knowledge must reference a verified `[page_id]` returned in the current turn's tool outputs.
2. Before emitting the `done` SSE event, a post-generation **Citation Validator** cross-checks cited `page_id`s against the retrieved authorized source set, strips any fabricated citations, and attaches canonical `{page_id, title, space_key, section_title, version, url}` objects.
3. When retrieval yields insufficient evidence (`rerank_score < threshold` or zero hits), `RovoCoordinatorAgent` explicitly informs the user that sufficient supporting documentation was not found rather than guessing.

---

## 5. SSE Streaming Protocol (`POST /api/v1/rovo/chat`)

FastAPI streams typed Server-Sent Events (`text/event-stream`):

```text
event: agent_status
data: {"agent": "RovoCoordinatorAgent", "status": "Analyzing intent..."}

event: tool_status
data: {"tool": "hybrid_search", "state": "running", "query": "billing architecture"}

event: sources
data: {"citations": [{"page_id": "...", "title": "Billing Summary", "space_key": "ARCH", "section_title": "Data Flow", "version": 4, "score": 0.91}]}

event: token
data: {"delta": "Based on the "}

event: action_confirmation_required
data: {"confirmation_id": "...", "action": "update_page", "page_id": "...", "diff": "..."}

event: done
data: {"conversation_id": "...", "message_id": "...", "citations": [...], "aborted": false}

event: error
data: {"code": "OLLAMA_TIMEOUT", "message": "Local LLM request timed out."}
```
