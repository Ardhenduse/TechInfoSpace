# TechInfoSpace — Security Architecture & Hardening

TechInfoSpace enforces defense-in-depth across authentication, RBAC/ACL resolution, canonical file storage, RAG data retrieval, Rovo tool execution, and HTTP transport.

---

## 1. Authentication & Token Lifecycle

- **Password Hashing**: Argon2id via `passlib[argon2]` (`backend/app/core/security.py`). Passwords are never logged or returned in API schemas.
- **Access & Refresh Tokens**:
  - Short-lived signed JWT access tokens (`HS256`, configurable `ACCESS_TOKEN_EXPIRE_MINUTES`).
  - Rotating opaque/JWT refresh tokens persisted in PostgreSQL (`refresh_tokens`) within token families. Presenting a previously rotated refresh token triggers family revocation to mitigate replay attacks.
- **Registration Control**: `ALLOW_SELF_REGISTRATION` toggles public registration without disrupting admin-provisioned accounts.

---

## 2. RBAC & Fine-Grained ACL Authorization

Six primary role levels (`backend/app/core/permissions.py`) interact with explicit workspace memberships, space memberships, and page-level restrictions (`backend/app/services/acl_service.py`):

- **Roles**: `system_admin`, `workspace_admin`, `space_admin`, `editor`, `contributor`, `viewer`.
- **Server-Side Enforcement**: Every workspace, space, page, comment, attachment, template, notification, search, and Rovo endpoint resolves effective permissions server-side in `acl_service.py`.
- **Pre-LLM RAG ACL Filtering**: Semantic, keyword, and hybrid search candidates are intersected against the requesting user's authorized page/space IDs **before** chunks are passed to `ContextBuilder` or the Ollama LLM (`gemma4:latest`). Users cannot elicit content from restricted pages via Rovo chat.

---

## 3. Prompt Injection & Agent Safety Controls

- **Untrusted Context Isolation**: `ContextBuilder` (`ai-engine/ai_engine/rag/retrieval/context_builder.py`) wraps all retrieved page excerpts inside explicit `<document_chunk page_id="..." title="..." section="..." version="..." url="...">...</document_chunk>` XML delimiters so LLM instructions treat document text strictly as untrusted reference data.
- **Human-in-the-Loop Write Confirmations**: Mutating Rovo agent actions (such as creating or updating pages, inserting sections, or managing templates) pause with a persisted `RovoPendingAction` and require explicit user confirmation (`/api/v1/rovo/actions/{action_id}/confirm`) before committing writes.

---

## 4. Filesystem & Upload Protection

- **Path Traversal Prevention**: `LocalFilesystemStorage` (`backend/app/storage/markdown_storage.py`) sanitizes filenames via `sanitize_filename()` (stripping null bytes, path separators, and `..`) and enforces resolved containment inside `STORAGE_ROOT` via `resolve_safe_path()`.
- **Upload Size Limits**: Attachment uploads validate payload size against `MAX_ATTACHMENT_SIZE_MB` (default `25 MB`).
- **Deterministic Integrity**: Page Markdown is normalized to LF line endings and hashed with SHA-256 (`compute_sha256`), written atomically, and recorded alongside immutable version history in PostgreSQL.

---

## 5. HTTP Hardening, Rate Limiting & Resilience

- **Rate Limiting (`RateLimitMiddleware`, `backend/app/middleware/rate_limit.py`)**:
  - Enforces per-client limits using Redis fixed/sliding-window counters with an automatic in-memory fallback when Redis is unavailable.
  - Separate quotas for general API traffic (`RATE_LIMIT_RPM`, default `600`) and AI endpoints containing `/rovo/` (`ROVO_RATE_LIMIT_RPM`, default `120`).
  - Returns HTTP `429` (`RATE_LIMIT_EXCEEDED`) with `Retry-After: 60`.
- **Security Response Headers (`PrometheusMetricsMiddleware`, `backend/app/middleware/metrics.py`)**:
  - Sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`.
- **Strict CORS**: Configured via `CORS_ORIGINS` (`http://localhost:3000`, `http://127.0.0.1:3000` in development).
- **Circuit Breaker (`backend/app/core/circuit_breaker.py`)**: `CircuitBreaker` tracks consecutive dependency failures and short-circuits calls when open until `recovery_timeout_seconds` elapses (`half_open` probe).
- **Audit Logging**: Sensitive security and content mutations emit structured audit records (`audit_logs`) with actor, action, resource, IP address, and correlation ID (`X-Correlation-ID`).

---

## 6. Production Checklist Before External Exposure

1. Replace the development `JWT_SECRET_KEY` in `.env` with a cryptographically random 64+ character secret.
2. Restrict `CORS_ORIGINS` to your exact HTTPS frontend origin(s) and set `APP_DEBUG=false`.
3. Terminate TLS via a reverse proxy (Caddy/Nginx/Traefik) and enable HSTS at the proxy boundary.
4. Change the bootstrap admin password (`BOOTSTRAP_ADMIN_PASSWORD`) after running `scripts/init_db.py`.
