# Database Schema — `TechInfoSpaceDB` (PostgreSQL)

> **Status**: Phase 0 Design Specification  
> **Database**: PostgreSQL (`TechInfoSpaceDB`)  
> **Migrations**: Alembic (`backend/alembic/`)

---

## 1. Design Principles

1. **PostgreSQL owns metadata, identity, hierarchy, permissions, versions, comments, audit logs, and outbox events.**
2. **Page bodies are NOT stored as the primary body column in PostgreSQL**—`pages` and `page_versions` store canonical relative file paths (`storage_rel_path`) and `SHA-256` content hashes pointing to `storage/`.
3. **Full-Text Search (FTS)**: `page_search_documents` stores an indexed `tsvector` (`search_tsv`) derived from page title, labels, and normalized plain text during indexing so PostgreSQL FTS / BM25 keyword retrieval stays synchronized without making PostgreSQL the content source of truth.
4. **UUIDv7 / UUIDv4 primary keys** across entities for safe distributed/idempotent operations.

---

## 2. Entity-Relationship Overview

```text
users ──< workspace_members >── workspaces ──< spaces ──< pages (self-ref parent_id)
  │                                  │           │          │
  ├──< user_groups >── groups        │           │          ├──< page_versions
  ├──< refresh_tokens                │           │          ├──< page_attachments
  └──< audit_logs                    │           │          ├──< page_restrictions
                                     │           │          ├──< page_labels >── labels
                                     │           │          ├──< comments (self-ref parent_id)
                                     │           │          ├──  page_search_documents (FTS)
                                     │           │          └──  page_index_state
                                     │           └──< space_permissions
                                     └──< templates
outbox_events (transactional queue for indexing, deletion, ACL sync)
rag_index_versions (blue-green index version registry)
rovo_conversations ──< rovo_messages
```

---

## 3. Core Tables Specification

### 3.1 Identity, Sessions & Groups

#### `users`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | |
| `email` | `VARCHAR(255)` | `UNIQUE, NOT NULL` | Lowercased on write |
| `username` | `VARCHAR(100)` | `UNIQUE, NOT NULL` | Used for `@mentions` |
| `full_name` | `VARCHAR(255)` | `NOT NULL` | |
| `password_hash` | `TEXT` | `NOT NULL` | Argon2id hash |
| `system_role` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'member'` | `system_admin` \| `member` |
| `avatar_url` | `TEXT` | `NULL` | |
| `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | |
| `last_login_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

#### `refresh_tokens`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | |
| `user_id` | `UUID` | `FK -> users(id) ON DELETE CASCADE` | Indexed |
| `token_hash` | `CHAR(64)` | `UNIQUE, NOT NULL` | SHA-256 of opaque refresh token |
| `family_id` | `UUID` | `NOT NULL` | Detects refresh-token reuse attacks |
| `user_agent` | `TEXT` | `NULL` | Session management metadata |
| `ip_address` | `INET` | `NULL` | |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | |
| `revoked_at` | `TIMESTAMPTZ` | `NULL` | Non-null if rotated/logged out |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

#### `groups` & `group_members`
- `groups`: `id (UUID PK)`, `workspace_id (UUID FK -> workspaces)`, `name (VARCHAR 120)`, `description (TEXT)`, `created_at`. Unique `(workspace_id, name)`.
- `group_members`: `group_id (UUID FK)`, `user_id (UUID FK)`, `added_at`. Composite PK `(group_id, user_id)`.

---

### 3.2 Workspaces & Spaces

#### `workspaces`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | |
| `slug` | `VARCHAR(100)` | `UNIQUE, NOT NULL` | URL-safe identifier |
| `name` | `VARCHAR(200)` | `NOT NULL` | |
| `description` | `TEXT` | `NULL` | |
| `owner_id` | `UUID` | `FK -> users(id)` | |
| `settings` | `JSONB` | `NOT NULL, DEFAULT '{}'` | |
| `is_archived` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

#### `workspace_members`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `workspace_id` | `UUID` | `PK, FK -> workspaces(id) ON DELETE CASCADE` | |
| `user_id` | `UUID` | `PK, FK -> users(id) ON DELETE CASCADE` | |
| `role` | `VARCHAR(32)` | `NOT NULL` | `workspace_admin` \| `editor` \| `contributor` \| `viewer` |
| `invited_by` | `UUID` | `FK -> users(id) NULL` | |
| `joined_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

#### `spaces`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | |
| `workspace_id` | `UUID` | `FK -> workspaces(id) ON DELETE CASCADE` | Indexed |
| `key` | `VARCHAR(32)` | `NOT NULL` | e.g., `ENG`, `ARCH`; unique per workspace |
| `name` | `VARCHAR(200)` | `NOT NULL` | |
| `description` | `TEXT` | `NULL` | |
| `icon` | `VARCHAR(64)` | `NULL` | Emoji or icon identifier |
| `is_private` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | If true, only explicit `space_permissions` principals have access |
| `created_by` | `UUID` | `FK -> users(id)` | |
| `is_archived` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

Unique constraint: `(workspace_id, key)`.

#### `space_permissions`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | |
| `space_id` | `UUID` | `FK -> spaces(id) ON DELETE CASCADE` | Indexed |
| `principal_type` | `VARCHAR(16)` | `NOT NULL` | `user` \| `group` |
| `principal_id` | `UUID` | `NOT NULL` | `user_id` or `group_id` |
| `role` | `VARCHAR(32)` | `NOT NULL` | `space_admin` \| `editor` \| `contributor` \| `viewer` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

Unique constraint: `(space_id, principal_type, principal_id)`.

---

### 3.3 Pages, Hierarchy, Versions, Restrictions & Collaboration

#### `pages`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | Globally unique page ID |
| `workspace_id` | `UUID` | `FK -> workspaces(id) ON DELETE CASCADE` | Denormalized for fast tenant scoping & ACLs |
| `space_id` | `UUID` | `FK -> spaces(id) ON DELETE CASCADE` | Indexed |
| `parent_id` | `UUID` | `FK -> pages(id) ON DELETE SET NULL, NULL` | Self-referencing tree |
| `path` | `TEXT` | `NOT NULL` | Materialized ancestor ID path (`/{root}/{parent}/{id}`) |
| `depth` | `INTEGER` | `NOT NULL, DEFAULT 0` | Tree depth |
| `sort_order` | `INTEGER` | `NOT NULL, DEFAULT 0` | Sibling ordering in sidebar |
| `slug` | `VARCHAR(255)` | `NOT NULL` | |
| `title` | `VARCHAR(500)` | `NOT NULL` | |
| `status` | `VARCHAR(24)` | `NOT NULL, DEFAULT 'draft'` | `draft` \| `published` \| `archived` |
| `version` | `INTEGER` | `NOT NULL, DEFAULT 1` | Current published/saved version; used for OCC |
| `storage_rel_path` | `TEXT` | `NOT NULL` | Relative to `storage/` root |
| `current_content_hash` | `CHAR(64)` | `NOT NULL` | SHA-256 of active `content.md` |
| `owner_id` | `UUID` | `FK -> users(id)` | |
| `last_edited_by` | `UUID` | `FK -> users(id)` | |
| `is_restricted` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | Enables explicit `page_restrictions` checks |
| `is_template` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | |
| `deleted_at` | `TIMESTAMPTZ` | `NULL` | Soft delete timestamp prior to cleanup |
| `published_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

Indexes:
- `(space_id, parent_id, sort_order)`
- `(workspace_id, status)` where `deleted_at IS NULL`
- `GIN` or `text_pattern_ops` on `path` for subtree lookups

#### `page_versions`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | |
| `page_id` | `UUID` | `FK -> pages(id) ON DELETE CASCADE` | |
| `version_number` | `INTEGER` | `NOT NULL` | Monotonic (`1, 2, 3...`) |
| `title` | `VARCHAR(500)` | `NOT NULL` | Title snapshot at this version |
| `version_rel_path` | `TEXT` | `NOT NULL` | e.g., `workspaces/.../versions/v3.md` |
| `content_hash` | `CHAR(64)` | `NOT NULL` | SHA-256 of `v{n}.md` |
| `byte_size` | `INTEGER` | `NOT NULL` | |
| `change_summary` | `VARCHAR(500)` | `NULL` | Optional commit/edit note |
| `is_draft` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | |
| `created_by` | `UUID` | `FK -> users(id)` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

Unique constraint: `(page_id, version_number)`.

#### `page_restrictions`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | |
| `page_id` | `UUID` | `FK -> pages(id) ON DELETE CASCADE` | |
| `principal_type` | `VARCHAR(16)` | `NOT NULL` | `user` \| `group` |
| `principal_id` | `UUID` | `NOT NULL` | |
| `access_level` | `VARCHAR(16)` | `NOT NULL` | `read` \| `edit` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

Unique constraint: `(page_id, principal_type, principal_id, access_level)`.

#### `labels`, `page_labels`, `page_attachments`, `comments`, `starred_pages`, `page_templates`, `notifications`
- `labels`: `id (UUID PK)`, `workspace_id (UUID FK)`, `name (VARCHAR 80)`, unique `(workspace_id, name)`.
- `page_labels`: `page_id (UUID FK)`, `label_id (UUID FK)`, composite PK `(page_id, label_id)`.
- `page_attachments`: `id (UUID PK)`, `page_id (UUID FK)`, `filename`, `mime_type`, `byte_size`, `sha256`, `storage_rel_path`, `uploaded_by`, `created_at`.
- `comments`: `id (UUID PK)`, `page_id (UUID FK)`, `parent_id (UUID FK NULL)`, `author_id (UUID FK)`, `body (TEXT)`, `anchor_ref (JSONB NULL)`, `is_resolved (BOOLEAN)`, `deleted_at`, `created_at`, `updated_at`.
- `starred_pages`: `user_id (UUID FK)`, `page_id (UUID FK)`, `created_at`, PK `(user_id, page_id)`.
- `page_templates`: `id (UUID PK)`, `workspace_id (UUID FK)`, `space_id (UUID FK NULL)`, `name`, `description`, `content_markdown (TEXT)`, `category`, `created_by`, `created_at`.
- `notifications`: `id (UUID PK)`, `user_id (UUID FK)`, `type`, `payload (JSONB)`, `is_read (BOOLEAN)`, `created_at`.

---

### 3.4 Audit Logs

#### `audit_logs`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `BIGSERIAL` | `PK` | High-volume append-only log |
| `workspace_id` | `UUID` | `NULL` | |
| `actor_id` | `UUID` | `NULL` | User or system worker |
| `action` | `VARCHAR(64)` | `NOT NULL` | e.g., `page.update`, `acl.grant`, `rovo.tool.delete_page` |
| `resource_type` | `VARCHAR(32)` | `NOT NULL` | |
| `resource_id` | `UUID` | `NULL` | |
| `correlation_id` | `VARCHAR(64)` | `NULL` | Matches request correlation ID |
| `metadata` | `JSONB` | `NOT NULL, DEFAULT '{}'` | Diff/summary without leaking secrets |
| `ip_address` | `INET` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Indexed |

---

### 3.5 Outbox & RAG Indexing State

#### `outbox_events`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | `PK` | |
| `aggregate_type` | `VARCHAR(32)` | `NOT NULL` | `page` \| `space` \| `acl` |
| `aggregate_id` | `UUID` | `NOT NULL` | `page_id` / `space_id` |
| `workspace_id` | `UUID` | `NOT NULL` | Enables tenant-fair scheduling |
| `event_type` | `VARCHAR(64)` | `NOT NULL` | `page.upserted`, `page.deleted`, `acl.updated`, `reindex.requested` |
| `payload` | `JSONB` | `NOT NULL` | `{page_id, version, content_hash, storage_rel_path}` |
| `idempotency_key` | `VARCHAR(160)` | `UNIQUE, NOT NULL` | Prevents duplicate enqueueing for same `(event_type, aggregate_id, version/hash)` |
| `status` | `VARCHAR(24)` | `NOT NULL, DEFAULT 'pending'` | `pending` \| `processing` \| `completed` \| `retry` \| `dead_letter` |
| `attempts` | `INTEGER` | `NOT NULL, DEFAULT 0` | |
| `max_attempts` | `INTEGER` | `NOT NULL, DEFAULT 5` | |
| `next_retry_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |
| `locked_at` | `TIMESTAMPTZ` | `NULL` | |
| `locked_by` | `VARCHAR(120)` | `NULL` | Worker instance ID |
| `last_error` | `TEXT` | `NULL` | |
| `processed_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

Critical Partial Index for `SKIP LOCKED` worker polling:
```sql
CREATE INDEX idx_outbox_claimable
  ON outbox_events (next_retry_at, created_at)
  WHERE status IN ('pending', 'retry');
```

#### `rag_index_versions`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `index_version` | `VARCHAR(64)` | `PK` | e.g., `v20261217_embeddinggemma2` |
| `embedding_model` | `VARCHAR(128)` | `NOT NULL` | e.g., `embeddinggemma-2:latest` |
| `embedding_dim` | `INTEGER` | `NOT NULL` | |
| `chroma_collection` | `VARCHAR(128)` | `NOT NULL` | |
| `status` | `VARCHAR(24)` | `NOT NULL` | `building` \| `validating` \| `active` \| `retired` |
| `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | Enforced single active row via partial unique index |
| `document_count` | `INTEGER` | `NOT NULL, DEFAULT 0` | |
| `chunk_count` | `INTEGER` | `NOT NULL, DEFAULT 0` | |
| `activated_at` | `TIMESTAMPTZ` | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

#### `page_index_state`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `page_id` | `UUID` | `PK, FK -> pages(id) ON DELETE CASCADE` | |
| `index_version` | `VARCHAR(64)` | `FK -> rag_index_versions(index_version)` | |
| `indexed_version` | `INTEGER` | `NOT NULL` | Last indexed `pages.version` |
| `indexed_content_hash` | `CHAR(64)` | `NOT NULL` | Used to skip unchanged content |
| `chunk_count` | `INTEGER` | `NOT NULL, DEFAULT 0` | |
| `status` | `VARCHAR(24)` | `NOT NULL` | `indexed` \| `pending` \| `failed` \| `deleted` |
| `last_error` | `TEXT` | `NULL` | |
| `indexed_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

#### `page_search_documents` (PostgreSQL Full-Text Search)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `page_id` | `UUID` | `PK, FK -> pages(id) ON DELETE CASCADE` | |
| `workspace_id` | `UUID` | `NOT NULL` | |
| `space_id` | `UUID` | `NOT NULL` | |
| `title` | `VARCHAR(500)` | `NOT NULL` | |
| `normalized_text` | `TEXT` | `NOT NULL` | Plaintext extracted for FTS/BM25 scoring |
| `search_tsv` | `TSVECTOR` | `NOT NULL` | Weighted `A` (title) + `B` (headings/labels) + `C` (body) |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | |

Index: `CREATE INDEX idx_page_search_tsv ON page_search_documents USING GIN (search_tsv);`

---

### 3.6 Rovo Conversations

#### `rovo_conversations` & `rovo_messages`
- `rovo_conversations`: `id (UUID PK)`, `workspace_id (UUID FK)`, `user_id (UUID FK)`, `title (VARCHAR 255)`, `context_page_id (UUID FK NULL)`, `created_at`, `updated_at`.
- `rovo_messages`: `id (UUID PK)`, `conversation_id (UUID FK ON DELETE CASCADE)`, `role (user|assistant|system)`, `content (TEXT)`, `citations (JSONB DEFAULT '[]')`, `agent_trace (JSONB DEFAULT '[]')`, `model_name (VARCHAR 128)`, `status (completed|aborted|error)`, `created_at`.

---

## 4. Effective ACL Resolution Rule

A user `U` (member of groups `G`) can **read** page `P` in space `S` and workspace `W` if and only if:
1. `U` is a member of `W` (or `U.system_role == 'system_admin'`), AND
2. `P.deleted_at IS NULL`, AND
3. If `P.status == 'draft'`, `U` is `P.owner_id`, `P.last_edited_by`, or has `editor`/`space_admin`/`workspace_admin` role in `S`/`W`, AND
4. Space access passes: `S.is_private == FALSE` OR `U`/any group in `G` has an entry in `space_permissions` for `S` (or `U` is `workspace_admin`), AND
5. Page restriction passes: `P.is_restricted == FALSE` OR `U`/any group in `G` has a `read` or `edit` row in `page_restrictions` for `P` (or `U` is `space_admin` / `workspace_admin`).
