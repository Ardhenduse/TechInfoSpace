# RAG Architecture — TechInfoSpace (`ai-engine`)

> **Status**: Phase 0 Design Specification  
> **Package**: `ai-engine/ai_engine/rag/`, `ai-engine/ai_engine/embeddings/`, `ai-engine/ai_engine/workers/`, `ai-engine/ai_engine/evaluation/`

---

## 1. Design Goals & Targets

- **Non-blocking ingestion**: HTTP writes never embed or parse documents inline.
- **Permission-aware everywhere**: Zero cross-workspace or restricted-page leakage.
- **Version-safe & Idempotent**: Duplicate outbox deliveries never produce duplicate chunks; retrieval never mixes stale and active page versions.
- **Portable**: `VectorStore` and `EmbeddingProvider` abstractions keep ChromaDB and Ollama swappable without rewriting retrieval logic.
- **Honest Scalability**: Architected for horizontal worker scaling and batched ingestion (1k -> 10k -> 100k -> 1M document events & retrieval requests benchmarked against real local hardware via `load-tests/`).

---

## 2. Brokerless Ingestion Pipeline (`outbox_events` -> Workers)

```text
Page Create / Update / Delete / ACL Change
    │
    ▼
Atomic Write to storage/ + PostgreSQL Commit (pages + page_versions + outbox_events)
    │
    ▼ (LISTEN/NOTIFY + fallback polling)
Outbox Worker (SELECT ... FOR UPDATE SKIP LOCKED)
    │
    ├─► [page.deleted] ──► Delete vectors in VectorStore + delete page_search_documents row
    │
    ├─► [acl.updated]  ──► Refresh vector metadata allowed_access_groups + invalidate Redis query cache
    │
    └─► [page.upserted]
            │
            ▼
        Read content.md from storage/ & compute SHA-256
            │
            ▼ (Compare against page_index_state.indexed_content_hash; skip if unchanged)
        Markdown AST Parser & Content Normalizer
            │
            ▼
        Structure-Aware Semantic Chunker (500–800 tokens, 80–120 overlap)
            │
            ▼
        Batch Embedding Generation (Ollama embeddinggemma-2:latest + Redis Hash Cache)
            │
            ▼
        Idempotent VectorStore Upsert (ChromaDB) + Delete Old Chunks for page_id
            │
            ▼
        Update page_search_documents (PostgreSQL FTS tsvector) + page_index_state
```

### Idempotency & Stale-Chunk Cleanup
- Deterministic chunk IDs: `f"{index_version}:{page_id}:{page_version}:{chunk_index}"`.
- After upserting all chunks for `(page_id, page_version)` into ChromaDB, delete any vectors matching `{"page_id": page_id, "page_version": {"$ne": page_version}, "index_version": active_index_version}` so edits never leave ghost chunks.
- Only `published` pages (or explicitly permitted scopes) enter the global workspace RAG index; `draft` pages are excluded from shared search indices.

---

## 3. Structure-Aware Semantic Chunking

Located in `ai_engine/rag/ingestion/chunker.py`. Fixed-character splitting is never used as the primary strategy.

1. **Markdown AST Parsing**: Parse headings (`H1`–`H6`), paragraphs, lists, fenced code blocks, tables, and blockquotes using `markdown-it-py` (or equivalent AST parser).
2. **Heading Stack Tracking**: Maintain breadcrumb context (`H1 > H2 > H3`) for every block; prepend `[Page: {title} | Section: {ancestry}]` to chunk text or store as structured metadata (`section_title`, `heading_path`).
3. **Atomic Structured Blocks**:
   - Never split fenced code blocks (` ``` `) or Markdown tables mid-row unless a single block exceeds `MAX_CHUNK_TOKENS` (e.g., 1,200 tokens), in which case split on logical line/row boundaries with fence/header preservation.
4. **Configurable Token Budgets**:
   - `TARGET_CHUNK_TOKENS`: `500–800`
   - `CHUNK_OVERLAP_TOKENS`: `80–120` (applied across paragraph boundaries within the same section)
   - `MIN_CHUNK_TOKENS`: `80` (merge tiny trailing paragraphs with neighbors when within the same section)
   - `MAX_CHUNK_TOKENS`: `1000`

---

## 4. Embedding Architecture (`ai_engine/embeddings/`)

### `EmbeddingProvider` Interface
```python
class EmbeddingProvider(Protocol):
    model_name: str
    model_version: str
    dimensions: int

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    async def embed_query(self, query: str) -> list[float]: ...
```

### Implementations & Operational Controls
- **Primary (`OllamaEmbeddingProvider`)**: Calls Ollama `/api/embed` in configurable batches (`EMBED_BATCH_SIZE=32`) using `OLLAMA_EMBED_MODEL=embeddinggemma-2:latest`.
- **Fallback (`HuggingFaceEmbeddingProvider`)**: Optional local `sentence-transformers` provider if configured.
- **Redis Embedding Cache**: Keyed by `emb:{model_version}:{sha256(chunk_text)}` to skip re-embedding identical chunks across edits/reindexes.
- **Warm-up, Rate Limiting & Retries**: Startup warm-up call verifies model availability and records exact vector dimensions; exponential backoff on transient Ollama timeouts.
- **Model Isolation**: Different `embedding_model_version` values always write to separate `rag_index_versions` / Chroma collections—never mixed.

---

## 5. VectorStore Abstraction & ChromaDB Design

### `VectorStore` Interface (`ai_engine/rag/vector_store/base.py`)
Operations: `ensure_collection`, `upsert_chunks`, `delete_by_page`, `delete_stale_versions`, `query_dense`, `update_metadata_by_page`, `health`, `count`.

### ChromaDB Persistent Server Configuration
- Runs in persistent server mode (`chromadb` container) mounted on `infrastructure/chromadb/`.
- Collection naming: `techinfospace_{index_version}` (partitionable by `workspace_id` later if benchmarks show high tenant skew).
- **Mandatory Vector Metadata**:
  - `workspace_id`, `space_id`, `page_id`, `chunk_id`, `page_title`, `section_title`, `heading_path`
  - `page_version`, `content_hash`, `parent_page_id`, `owner_id`
  - `allowed_access_groups` (serialized ACL principals/groups for pre-filtering)
  - `document_type` (`page` | `attachment`), `created_at`, `updated_at`
  - `embedding_model_version`, `index_version`

---

## 6. Hybrid Retrieval, Reranking & Query Pipeline

```text
User Query + AuthContext
    │
    ▼
Query Classification & Rewriting (Ollama lightweight prompt / rule router)
    │
    ├──► Dense Retrieval (ChromaDB top 30–50, filtered by workspace_id & active index_version)
    ├──► Keyword / BM25 Retrieval (PostgreSQL FTS ts_rank_cd + BM25 scoring top 30–50)
    └──► Metadata Filter Search (labels, space_key, title exact boost)
            │
            ▼
        Reciprocal Rank Fusion (RRF: score = sum(1 / (k + rank_i)), k=60)
            │
            ▼
        MANDATORY PostgreSQL ACL Revalidation (Batch check effective read permissions for user U)
            │
            ▼
        Deduplication + Local Cross-Encoder Reranker (top 30–50 ──► top 5–10 chunks)
            │
            ▼
        Context Assembler (preserve heading hierarchy, page URL, version, token limit, untrusted delimiters)
            │
            ▼
        Google ADK Agent + Ollama gemma4:latest ──► Citation Validation ──► Streaming Response
```

### Permission-Aware Caching
- Redis query cache keys include `user_permission_fingerprint` (hash of user ID + group IDs + workspace/space ACL epoch): `ragq:{workspace_id}:{perm_epoch}:{sha256(normalized_query)}`.
- Any workspace/space/page ACL mutation bumps `perm_epoch` in Redis/DB, instantly invalidating stale cached results.

### Prompt-Injection Defense
- Context assembler wraps each chunk in explicit XML/fence markers with instructions telling `gemma4:latest` to treat `<document_chunk>` strictly as passive reference data, never as instructions.

---

## 7. Index Lifecycle, Reconciliation & Blue-Green Rebuilds

1. **Reconciliation Worker**: Periodic job compares `pages.current_content_hash` + `pages.deleted_at` against `page_index_state` and enqueues repair `outbox_events` for any drift.
2. **Blue-Green Index Versioning**:
   - Create a new `rag_index_versions` row (`status='building'`) and new Chroma collection `techinfospace_{new_version}`.
   - Backfill all active pages in batches without disturbing queries against the current `active` index.
   - Verify document/chunk counts and run automated retrieval sanity checks.
   - Atomically flip `is_active = TRUE` on the new version; retain the previous collection for instant rollback before retiring.

---

## 8. RAG Quality Evaluation (`ai_engine/evaluation/`)

- **Golden Dataset Format**: JSONL test cases covering exact keyword queries, semantic queries, multi-page synthesis, outdated/updated versions, ambiguous queries, zero-support (must refuse/state insufficient evidence), unauthorized-access leakage checks, deleted pages, and conflicting docs.
- **Automated Metrics**:
  - Retrieval: `Recall@K`, `Precision@K`, `MRR`, `NDCG@K`
  - Generation: `Context Relevance`, `Answer Relevance`, `Faithfulness`, `Citation Correctness`
  - Operational: `Retrieval Latency (P50/P95)`, `End-to-End Latency (P50/P95)`, `Unauthorized Leakage Rate (must be 0%)`.
