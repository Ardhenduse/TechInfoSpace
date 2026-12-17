# API Documentation — TechInfoSpace (`/api/v1`)

> **Status**: Phase 0 API Contract  
> **Backend**: FastAPI (`backend/app/api/v1/`)  
> **Frontend Clients**: Axios (`frontend/tech-info-space-web/services/`) + `fetch` SSE (`rovoService.ts`)

---

## 1. API Conventions

- **Base Prefix**: `/api/v1`
- **Authentication**: `Authorization: Bearer <jwt_access_token>`
- **Correlation ID**: Accepts/returns `X-Correlation-ID` on every request.
- **OpenAPI Docs**: Served locally at `/docs` (Swagger UI) and `/openapi.json`.
- **Standard Error Envelope**:
  ```json
  {
    "error": {
      "code": "PAGE_VERSION_CONFLICT",
      "message": "Page was modified by another user.",
      "correlation_id": "req_01J...",
      "details": {"current_version": 5}
    }
  }
  ```

---

## 2. Authentication & Users (`/api/v1/auth`, `/api/v1/users`)

| Method | Path | Description | Auth |
|---|---|---|---|
| `POST` | `/api/v1/auth/register` | Register user account | Public (or Admin-gated via config) |
| `POST` | `/api/v1/auth/login` | Issue JWT access token + rotating refresh token | Public |
| `POST` | `/api/v1/auth/refresh` | Rotate refresh token & issue new access token | Refresh token |
| `POST` | `/api/v1/auth/logout` | Revoke active refresh token / session | Bearer |
| `GET` | `/api/v1/auth/me` | Current user profile & effective roles | Bearer |
| `GET` | `/api/v1/users` | List/search users (workspace member lookup / admin) | Bearer |
| `PATCH` | `/api/v1/users/{user_id}` | Update profile or admin status/role | Self / System Admin |
| `GET` | `/api/v1/users/me/sessions` | List active refresh token sessions | Bearer |
| `DELETE` | `/api/v1/users/me/sessions/{session_id}` | Revoke specific session | Bearer |

### Frontend Axios Refresh Contract (`services/apiClient.ts`)
- Attaches `Authorization: Bearer <accessToken>` on outgoing requests.
- On `401 Unauthorized`, executes a single-flight `POST /api/v1/auth/refresh` call, queues concurrent failed requests, updates `authSlice`, and replays queued requests (logging out cleanly if refresh fails).

---

## 3. Workspaces & Spaces (`/api/v1/workspaces`, `/api/v1/spaces`)

### Workspaces
| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/workspaces` | List workspaces accessible to current user |
| `POST` | `/api/v1/workspaces` | Create workspace |
| `GET` | `/api/v1/workspaces/{workspace_id}` | Get workspace details |
| `PATCH` | `/api/v1/workspaces/{workspace_id}` | Update workspace settings/metadata |
| `DELETE` | `/api/v1/workspaces/{workspace_id}` | Archive/delete workspace (Workspace/System Admin) |
| `GET` | `/api/v1/workspaces/{workspace_id}/members` | List workspace members & roles |
| `POST` | `/api/v1/workspaces/{workspace_id}/members` | Invite/add user with workspace role |
| `PATCH` | `/api/v1/workspaces/{workspace_id}/members/{user_id}` | Update workspace role |
| `DELETE` | `/api/v1/workspaces/{workspace_id}/members/{user_id}` | Remove member |

### Spaces
| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/spaces?workspace_id=...` | List accessible spaces in workspace |
| `POST` | `/api/v1/spaces` | Create space (`key`, `name`, `description`, `icon`, `is_private`) |
| `GET` | `/api/v1/spaces/{space_id}` | Get space overview & member permissions |
| `PATCH` | `/api/v1/spaces/{space_id}` | Edit space details / privacy |
| `DELETE` | `/api/v1/spaces/{space_id}` | Archive/delete space |
| `GET` | `/api/v1/spaces/{space_id}/tree` | Expandable hierarchical page tree for sidebar |
| `PUT` | `/api/v1/spaces/{space_id}/permissions` | Manage space user/group ACLs |

---

## 4. Pages, Versions, Attachments & Comments (`/api/v1/pages`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/pages` | Create page (`space_id`, `parent_id?`, `title`, `content_md`, `status`, `labels?`) |
| `GET` | `/api/v1/pages/{page_id}` | Get page metadata + Markdown body (`content_md`) + effective permissions |
| `PUT` | `/api/v1/pages/{page_id}` | Update page (`expected_version` required for optimistic concurrency; creates new `v{n}.md` + outbox event) |
| `PATCH` | `/api/v1/pages/{page_id}/draft` | Autosave draft snapshot without publishing |
| `POST` | `/api/v1/pages/{page_id}/publish` | Publish current draft |
| `DELETE` | `/api/v1/pages/{page_id}` | Soft-delete page + enqueue vector/FTS cleanup |
| `POST` | `/api/v1/pages/{page_id}/move` | Move page to new `parent_id` or `space_id` |
| `POST` | `/api/v1/pages/{page_id}/copy` | Duplicate page (optionally with children) |
| `GET` | `/api/v1/pages/{page_id}/history` | List immutable version records |
| `GET` | `/api/v1/pages/{page_id}/history/{version_number}` | Retrieve historical Markdown snapshot + diff metadata |
| `POST` | `/api/v1/pages/{page_id}/restore/{version_number}` | Restore historical version as new version |
| `PUT` | `/api/v1/pages/{page_id}/restrictions` | Update page-level read/edit ACLs (triggers ACL outbox sync) |
| `POST` | `/api/v1/pages/{page_id}/attachments` | Multipart upload (MIME & size validated) |
| `GET` | `/api/v1/pages/{page_id}/attachments/{attachment_id}` | Authorized download/inline image serve |
| `GET` | `/api/v1/pages/{page_id}/export` | Export `.md` or `.zip` bundle |
| `POST` | `/api/v1/spaces/{space_id}/import` | Import Markdown file(s) as new page(s) |
| `GET` / `POST` | `/api/v1/pages/{page_id}/comments` | List/create threaded page comments |
| `PATCH` / `DELETE` | `/api/v1/comments/{comment_id}` | Edit/resolve/delete comment |

---

## 5. Search (`/api/v1/search`)

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/search` | Hybrid/keyword/semantic search (`q`, `workspace_id`, `space_id?`, `mode=hybrid\|keyword\|semantic`, `labels?`, `limit`, `offset`) |
| `GET` | `/api/v1/pages/{page_id}/related` | Vector + link similarity recommendations (ACL-filtered) |

---

## 6. Rovo Agentic AI (`/api/v1/rovo`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/rovo/chat` | SSE streaming AI chat (`workspace_id`, `conversation_id?`, `message`, `context_page_id?`) |
| `POST` | `/api/v1/rovo/actions/{confirmation_id}/confirm` | Approve/reject pending write/destructive AI tool action |
| `GET` | `/api/v1/rovo/conversations` | List user's Rovo conversations |
| `GET` | `/api/v1/rovo/conversations/{id}` | Load conversation messages & citations |
| `PATCH` | `/api/v1/rovo/conversations/{id}` | Rename conversation title |
| `DELETE` | `/api/v1/rovo/conversations/{id}` | Delete conversation |
| `POST` | `/api/v1/rovo/summarize` | Summarize page(s) or space |
| `POST` | `/api/v1/rovo/generate-draft` | Generate structured Markdown draft from prompt/context |
| `POST` | `/api/v1/rovo/edit-assist` | Inline AI rewrite/simplify/explain returning Markdown diff preview |

### Frontend Streaming Contract (`services/rovoService.ts` + `store/thunks/rovoThunks.ts`)
- `POST /api/v1/rovo/chat` is consumed via `fetch()` + `ReadableStream` + `AbortController` (supporting **Stop generation** and streaming token updates into `rovoSlice`).
- Events emitted: `agent_status`, `tool_status`, `sources`, `token`, `action_confirmation_required`, `done`, `error`.

---

## 7. Indexing & Administration (`/api/v1/indexing`, `/api/v1/admin`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/indexing/reindex/{page_id}` | Enqueue immediate page reindex into `outbox_events` |
| `GET` | `/api/v1/indexing/status/{page_id}` | Current `page_index_state` & active index version |
| `POST` | `/api/v1/admin/indexing/blue-green-rebuild` | Trigger new index version build (System Admin) |
| `GET` | `/api/v1/admin/health` | Aggregate health of FastAPI, `TechInfoSpaceDB`, Redis, ChromaDB, Ollama, and outbox worker lag |
| `GET` | `/api/v1/admin/indexing/metrics` | Indexed counts, chunk counts, error rates |
| `GET` | `/api/v1/admin/queues` | Outbox `pending` / `retry` / `processing` / `dead_letter` counts + replay endpoint |
| `POST` | `/api/v1/admin/queues/replay-dead-letter` | Requeue failed `outbox_events` |
| `GET` | `/api/v1/admin/audit-logs` | Filterable audit log query (Workspace/System Admin) |
