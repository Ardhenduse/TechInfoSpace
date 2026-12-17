# Confluence Clone with Rovo AI --- Antigravity Master Prompt

## Project Overview

Build a production-grade, locally hosted Confluence-like knowledge
management and collaboration platform with an integrated Agentic AI
assistant inspired by Atlassian Rovo.

The application has two main applications:

1.  **Frontend:** Next.js web application.
2.  **Backend:** Python FastAPI application with Google Agent
    Development Kit (Google ADK) for Agentic AI orchestration and RAG.

Everything must run locally. Avoid paid cloud services and cloud-hosted
AI APIs.

### Core technology requirements

-   Frontend: Next.js, TypeScript, Tailwind CSS.
-   UI components: shadcn/ui.
-   Rich-text editor: MDXEditor.
-   Backend: Python, FastAPI.
-   Agent framework: Google ADK.
-   LLM runtime: Ollama.
-   Local LLM: Gemma 4 or another configurable Ollama model.
-   Database: PostgreSQL.
-   Vector database: ChromaDB.
-   Page-content source of truth: Markdown (`.md`) files.
-   Cache: Redis.
-   Background processing: Celery or an equivalent asynchronous worker
    architecture.
-   Message broker: RabbitMQ or Redis Streams.
-   Search: PostgreSQL Full-Text Search initially, with BM25/hybrid
    retrieval support.
-   Embeddings: configurable local embedding model through Ollama or a
    compatible local runtime.
-   Reranking: local cross-encoder reranker.
-   File storage: local filesystem with an abstraction for future object
    storage.
-   Deployment: Docker Compose.

All services must be configurable and executable locally.

------------------------------------------------------------------------

# 1. High-Level Architecture

Build a modular architecture with clear separation of responsibilities.

## Frontend application

The Next.js application is responsible for:

-   Authentication UI.
-   Dashboard.
-   Workspace management.
-   Space management.
-   Page management.
-   Rich-text editing.
-   Page navigation.
-   Comments.
-   Notifications.
-   Search.
-   Rovo AI chat interface.
-   AI-generated content.
-   Administration.
-   User and permission management.

## Backend application

The Python FastAPI application is responsible for:

-   Authentication and authorization.
-   Workspace APIs.
-   Space APIs.
-   Page APIs.
-   Markdown file management.
-   Version management.
-   Search APIs.
-   RAG pipeline.
-   Google ADK agents.
-   Tool execution.
-   AI orchestration.
-   Background job management.
-   Document indexing.
-   Embedding generation.
-   Vector database management.
-   Permission-aware retrieval.
-   Audit logging.

## Supporting infrastructure

Run the following services locally:

-   PostgreSQL.
-   ChromaDB.
-   Redis.
-   RabbitMQ, if selected as the message broker.
-   Ollama.
-   FastAPI.
-   Next.js.
-   Background indexing workers.
-   RAG workers.
-   Monitoring and observability services.

------------------------------------------------------------------------

# 2. Confluence Features

## 2.1 Authentication and user management

Implement:

-   User registration.
-   Login and logout.
-   JWT-based authentication.
-   Refresh tokens.
-   Password hashing.
-   User profiles.
-   User roles.
-   Account administration.
-   Session management.

Support these roles:

-   System Administrator.
-   Workspace Administrator.
-   Space Administrator.
-   Editor.
-   Contributor.
-   Viewer.

Implement permission checks at both API and data-access layers.

## 2.2 Workspace management

Users should be able to:

-   Create, update, and delete workspaces.
-   Invite users.
-   Assign workspace roles.
-   Configure workspace permissions.

## 2.3 Space management

Implement Confluence-like spaces with:

-   Create, edit, and delete.
-   Space description and icon.
-   Space permissions.
-   Space members.
-   Space-level administration.

## 2.4 Page management

Implement a hierarchical page structure with:

-   Create, edit, delete, and duplicate pages.
-   Move and copy pages.
-   Nested pages and parent-child relationships.
-   Page templates.
-   Page labels.
-   Page restrictions.
-   Page ownership.
-   Page history.
-   Page publishing and drafts.
-   Archived pages.
-   Page comments.

Implement a dynamic sidebar with expandable page trees.

## 2.5 MDXEditor integration

Use MDXEditor as the primary rich-text editing experience.

Support:

-   Headings and paragraphs.
-   Bold, italic, underline, and strikethrough.
-   Lists and checklists.
-   Tables.
-   Code blocks with syntax highlighting.
-   Images and links.
-   Blockquotes.
-   Markdown shortcuts.
-   File attachments.
-   Mermaid diagrams.
-   Callouts.
-   Page mentions and user mentions.

Provide:

-   Edit mode.
-   Preview mode.
-   Autosave and manual save.
-   Publishing.
-   Draft restoration.
-   Version comparison.

Persist actual page content as Markdown files. Do not store the complete
page body as the primary content source in PostgreSQL.

------------------------------------------------------------------------

# 3. Markdown File Storage Architecture

Markdown files are the canonical source of truth for page content.

Example:

``` text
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
                image1.png
                document1.pdf
              versions/
                v1.md
                v2.md
                v3.md
```

### PostgreSQL stores

-   Users.
-   Workspaces.
-   Spaces.
-   Page IDs.
-   Page titles.
-   Page hierarchy.
-   Page metadata.
-   Permissions.
-   Labels.
-   Version metadata.
-   Comments.
-   Audit records.
-   File paths.
-   Indexing status.

### Markdown files store

-   Actual page content.
-   Markdown formatting.
-   Embedded content.
-   Code blocks.
-   Tables.
-   Links.
-   Image references.
-   Other supported page elements.

### Important requirements

1.  Every page must have a globally unique ID.
2.  Every page must have a stable file location.
3.  Every edit must create a new version.
4.  Never overwrite the previous version without retaining history.
5.  Use atomic file writes.
6.  Implement file locking or optimistic concurrency control.
7.  Implement content hashing.
8.  Implement recovery for incomplete file operations.
9.  Prevent path traversal and unauthorized file access.
10. Support Markdown import and export.

Implement a transactional metadata and filesystem coordination strategy.
Use a database-backed outbox pattern so page changes cannot silently
become disconnected from the indexing pipeline.

------------------------------------------------------------------------

# 4. Rovo AI --- Agentic AI Assistant

Build an intelligent assistant inspired by Atlassian Rovo.

The AI assistant should be accessible from a global chat interface. It
must understand the user's workspace and answer questions using only
authorized knowledge.

Example requests:

-   Summarize this space.
-   Find documentation about a particular feature.
-   What was the decision regarding a specific project?
-   Find all pages discussing a particular API.
-   Compare two technical documents.
-   Summarize recent changes.
-   Explain the architecture of a project.
-   Find pages related to a particular topic.
-   Create a new documentation page.
-   Update an existing page.
-   Generate meeting minutes.
-   Generate technical documentation.
-   Create a project plan.
-   Find outdated documentation.
-   Identify conflicting documentation.
-   Explain a process using multiple pages.

## 4.1 Google ADK integration

Use Google Agent Development Kit (ADK) as the primary agent
orchestration framework.

Implement a multi-agent architecture.

### Agent 1: Rovo Coordinator Agent

Responsibilities:

-   Understand user queries.
-   Identify user intent.
-   Determine whether RAG is required.
-   Select specialist agents.
-   Coordinate multiple agents.
-   Combine agent responses.
-   Maintain conversation context.
-   Return structured responses.

### Agent 2: Knowledge Retrieval Agent

Responsibilities:

-   Search workspace documents.
-   Perform semantic retrieval.
-   Perform keyword retrieval.
-   Execute hybrid search.
-   Apply permission filters.
-   Retrieve relevant chunks.
-   Rerank results.
-   Return source references.

### Agent 3: Page Management Agent

Responsibilities:

-   Create pages.
-   Update pages.
-   Delete pages when authorized.
-   Move pages.
-   Retrieve page metadata.
-   Retrieve page history.
-   Create page drafts.

All write operations must require appropriate permissions and explicit
user confirmation where destructive or consequential.

### Agent 4: Documentation Agent

Responsibilities:

-   Generate technical documentation.
-   Generate API documentation.
-   Generate architecture documentation.
-   Generate meeting minutes.
-   Summarize documents.
-   Convert notes into structured pages.
-   Improve existing documentation.

### Agent 5: Research Agent

Responsibilities:

-   Investigate topics across multiple pages.
-   Compare information.
-   Identify related documents.
-   Identify contradictions.
-   Generate consolidated research reports.
-   Provide source citations.

### Agent 6: Administration Agent

Responsibilities:

-   Search users and spaces.
-   Check permissions.
-   Identify orphaned pages.
-   Find outdated documentation.
-   Generate workspace reports.

Do not allow AI agents to bypass authorization rules.

## 4.2 Agent tools

Expose backend functionality through well-defined ADK tools.

Examples:

-   `search_pages()`
-   `semantic_search()`
-   `hybrid_search()`
-   `get_page()`
-   `get_page_metadata()`
-   `get_page_history()`
-   `create_page()`
-   `update_page()`
-   `delete_page()`
-   `list_spaces()`
-   `list_workspace_pages()`
-   `get_user_permissions()`
-   `summarize_page()`
-   `compare_pages()`
-   `search_related_pages()`

All tools must independently validate authorization.

## 4.3 Rovo chat UI

Build a modern AI chat interface with:

-   Streaming responses.
-   Conversation history.
-   New conversations.
-   Chat titles.
-   Source citations.
-   Clickable source references.
-   Suggested questions.
-   Follow-up questions.
-   Markdown rendering.
-   Code-block rendering.
-   Copy response.
-   Regenerate response.
-   Stop generation.
-   AI tool execution status.
-   Display of retrieved documents.
-   Display of agent activity.

Users must be able to click a citation and open the corresponding
Confluence page.

------------------------------------------------------------------------

# 5. Production-Grade RAG Architecture

This is one of the most important parts of the project.

Design the RAG pipeline as an independent, modular, scalable subsystem.

The system must be designed for these targets:

-   One million document or page-change events.
-   One million AI retrieval requests over a defined load-test window.
-   Large workspaces containing millions of chunks.
-   Multiple concurrent indexing workers.
-   Multiple concurrent retrieval workers.
-   Continuous document updates.
-   Document deletion and reindexing.
-   Permission-aware retrieval.

Do not assume one local machine can handle one million concurrent
requests. Build a horizontally scalable architecture, establish
measurable service-level objectives, and benchmark actual hardware
capacity.

## 5.1 RAG ingestion pipeline

Implement this pipeline:

``` text
Document Creation / Update
          |
          v
Markdown File Storage
          |
          v
Database Transaction + Outbox
          |
          v
Indexing Event Queue
          |
          v
Document Change Detection
          |
          v
Markdown Parsing
          |
          v
Content Normalization
          |
          v
Metadata Extraction
          |
          v
Semantic Chunking
          |
          v
Chunk Validation
          |
          v
Embedding Generation
          |
          v
Embedding Cache
          |
          v
ChromaDB Upsert
          |
          v
BM25 / Keyword Index Update
          |
          v
Index Version Update
          |
          v
Indexing Complete
```

## 5.2 Document ingestion pipeline

Whenever a Markdown page is created or modified:

1.  Save the Markdown file.
2.  Persist page metadata and a new version.
3.  Create an outbox event in the same database transaction.
4.  Publish the event to the indexing queue.
5.  Read the Markdown file.
6.  Calculate its content hash.
7.  Compare it against the previous indexed hash.
8.  Skip unchanged content.
9.  Parse Markdown.
10. Extract headings and sections.
11. Extract metadata.
12. Split content into semantic chunks.
13. Generate embeddings.
14. Upsert vectors into ChromaDB.
15. Update the keyword search index.
16. Mark the page as successfully indexed.

Implement retries, dead-letter queues, exponential backoff, and
idempotent processing.

## 5.3 Intelligent chunking strategy

Do not use simple fixed-character splitting as the only chunking
strategy.

Implement structure-aware semantic chunking.

Consider:

-   Markdown headings.
-   Subheadings.
-   Paragraph boundaries.
-   Lists.
-   Tables.
-   Code blocks.
-   Blockquotes.
-   Page metadata.
-   Document hierarchy.

Each chunk must preserve its original context.

Recommended configurable defaults:

-   Target chunk size: 500--800 tokens.
-   Chunk overlap: 80--120 tokens.
-   Maximum chunk size: configurable.
-   Minimum chunk size: configurable.

Avoid splitting code blocks, tables, and important structured content
unnecessarily.

Store section titles and parent headings with every chunk.

## 5.4 Embedding architecture

Create an embedding provider abstraction.

Support:

-   Ollama embeddings.
-   Local Hugging Face embedding models.
-   Configurable embedding dimensions.
-   Embedding model versioning.

Requirements:

-   Batch embedding generation.
-   Asynchronous processing.
-   Embedding caching.
-   Duplicate detection.
-   Rate limiting.
-   Retry mechanisms.
-   Model warm-up.
-   Model version tracking.

Do not mix embeddings generated by incompatible models in the same
index.

When the embedding model changes, implement a new index version and
controlled reindexing.

## 5.5 ChromaDB architecture

Use ChromaDB in persistent server mode. Do not use an in-memory ChromaDB
instance for production workloads.

Organize collections using a deliberate isolation and scaling strategy.

Store this metadata with every vector:

-   `workspace_id`
-   `space_id`
-   `page_id`
-   `chunk_id`
-   `page_title`
-   `section_title`
-   `page_version`
-   `content_hash`
-   `parent_page_id`
-   `owner_id`
-   `allowed_access_groups`
-   `document_type`
-   `created_at`
-   `updated_at`
-   `embedding_model_version`
-   `index_version`

Requirements:

-   Persistent storage.
-   Batch upserts.
-   Metadata filtering.
-   Idempotent upserts.
-   Deletion handling.
-   Collection management.
-   Index version management.
-   Backup and restore.
-   Health monitoring.

Implement a vector-store abstraction so the application can later
support Qdrant or another distributed vector database without rewriting
the RAG pipeline.

Benchmark ChromaDB under realistic workloads. Define sharding or
collection partitioning only where measurements justify it.

## 5.6 Hybrid retrieval

Implement hybrid search combining:

1.  Dense vector search.
2.  BM25 keyword search.
3.  Metadata filtering.
4.  Optional exact phrase matching.

Use Reciprocal Rank Fusion (RRF) or another configurable fusion
algorithm to combine results.

Apply permission filtering before exposing document content to the LLM.

Do not rely on the LLM to enforce security.

## 5.7 Reranking pipeline

After retrieving initial candidates:

1.  Retrieve the top 30--50 candidate chunks.
2.  Apply metadata and permission filters.
3.  Remove duplicate chunks.
4.  Run a local cross-encoder reranker.
5.  Select the top 5--10 relevant chunks.
6.  Preserve citation metadata.
7.  Pass selected context to the LLM.

Make candidate counts configurable.

## 5.8 Context assembly

Implement intelligent context assembly.

Requirements:

-   Remove duplicate information.
-   Preserve document hierarchy.
-   Include relevant headings.
-   Respect context-window limits.
-   Prioritize relevance.
-   Include document title and page URL.
-   Include page version.
-   Track source attribution.
-   Avoid irrelevant chunks.

Every factual answer based on workspace content should include source
citations.

## 5.9 RAG query pipeline

Implement this retrieval flow:

``` text
User Query
    |
    v
Authentication
    |
    v
Authorization Context
    |
    v
Query Classification
    |
    v
Query Rewriting
    |
    v
Embedding Generation
    |
    v
Parallel Retrieval
    |
    +---- Vector Search
    |
    +---- BM25 Search
    |
    +---- Metadata Search
    |
    v
Result Fusion
    |
    v
Permission Validation
    |
    v
Reranking
    |
    v
Context Assembly
    |
    v
Google ADK Agent
    |
    v
Local LLM
    |
    v
Answer Generation
    |
    v
Citation Validation
    |
    v
Streaming Response to UI
```

Implement query caching where appropriate, with strict user- and
permission-aware cache keys.

## 5.10 Document update and deletion

Document changes must be reflected in the RAG index reliably.

Implement:

-   Incremental indexing.
-   Partial reindexing.
-   Content-hash comparison.
-   Version-based indexing.
-   Deleted-page cleanup.
-   Stale-vector cleanup.
-   Failed-job recovery.
-   Reconciliation jobs.
-   Full reindexing.
-   Index health checks.

Avoid duplicate vectors when the same indexing event is processed
multiple times.

Use version-aware indexing so users never receive a mixture of
incompatible page versions.

For major index rebuilds, support blue-green index deployment:

1.  Build a new index version.
2.  Validate document and chunk counts.
3.  Run retrieval evaluations.
4.  Switch the active index.
5.  Retain the previous index for rollback.

## 5.11 Million-scale architecture

Design for high throughput without assuming a single-process
architecture.

Implement:

-   Stateless FastAPI API instances.
-   Independent ingestion workers.
-   Independent embedding workers.
-   Independent retrieval workers.
-   Queue-based load leveling.
-   Horizontal worker scaling.
-   Batching.
-   Backpressure.
-   Rate limiting.
-   Request timeouts.
-   Circuit breakers.
-   Connection pooling.
-   Caching.
-   Database indexing.
-   Queue monitoring.

Use Redis for distributed caching and short-lived coordination where
appropriate.

Use PostgreSQL as the durable metadata and event store.

Use RabbitMQ or Redis Streams for asynchronous indexing events.

Do not place long-running embedding or indexing work directly inside
HTTP request handlers.

Create configurable worker concurrency and queue partitioning.

Support tenant-aware workloads and prevent noisy-neighbor problems.

Provide performance benchmarks for:

-   1,000 documents.
-   10,000 documents.
-   100,000 documents.
-   1 million documents.
-   1 million retrieval requests over a configurable test duration.

Measure:

-   Requests per second.
-   Indexing throughput.
-   Embedding throughput.
-   Queue latency.
-   Retrieval latency.
-   End-to-end response latency.
-   Memory consumption.
-   CPU consumption.
-   Database performance.
-   Error rates.

Document hardware requirements and actual throughput achieved.

------------------------------------------------------------------------

# 6. RAG Quality and Evaluation

Build a proper RAG evaluation framework.

Do not consider the pipeline production-ready simply because it can
retrieve vectors.

Implement evaluation datasets containing questions, expected documents,
and expected answers.

Measure:

-   Recall@K.
-   Precision@K.
-   Mean Reciprocal Rank.
-   NDCG.
-   Context relevance.
-   Answer relevance.
-   Faithfulness.
-   Citation correctness.
-   Retrieval latency.
-   End-to-end latency.

Include test cases for:

-   Exact keyword questions.
-   Semantic questions.
-   Multi-page questions.
-   Questions about old versions.
-   Questions with ambiguous wording.
-   Questions with no supporting documents.
-   Unauthorized document retrieval.
-   Deleted documents.
-   Updated documents.
-   Conflicting documentation.

The AI must explicitly say when sufficient supporting information is
unavailable. Avoid hallucinating information.

------------------------------------------------------------------------

# 7. Permission-Aware RAG

This is a critical security requirement.

A user must never retrieve information from a page they cannot access.

Implement access control at:

-   Workspace level.
-   Space level.
-   Page level.
-   User level.
-   Group level.

Requirements:

1.  Resolve the authenticated user's effective permissions.
2.  Apply permission filters during retrieval.
3.  Revalidate authorization before returning source content.
4.  Prevent unauthorized chunks from entering the LLM context.
5.  Apply permission-aware caching.
6.  Invalidate relevant caches when permissions change.
7.  Prevent cross-workspace information leakage.
8.  Record audit logs for sensitive operations.

Never trust client-provided workspace IDs or permission metadata.
Enforce access rules on the backend.

------------------------------------------------------------------------

# 8. Advanced Rovo Features

## 8.1 Global knowledge search

Search across:

-   All accessible spaces.
-   All accessible pages.
-   Page titles.
-   Page content.
-   Attachments where supported.
-   Labels.
-   Comments where permitted.

Support natural-language and traditional keyword searches.

## 8.2 AI page summarization

Allow users to summarize:

-   Individual pages.
-   Multiple pages.
-   Entire spaces.
-   Project documentation.

## 8.3 AI page generation

Allow users to generate:

-   Technical documentation.
-   Project plans.
-   Meeting minutes.
-   Architecture documents.
-   API documentation.
-   Requirement documents.

Generate a Markdown draft and allow users to edit it before publishing.

## 8.4 AI page editing

Allow users to request:

-   Rewrite this section.
-   Improve formatting.
-   Add missing details.
-   Explain this code.
-   Convert notes into documentation.
-   Simplify technical content.

Require user confirmation before saving modifications.

## 8.5 Knowledge discovery

Provide:

-   Related pages.
-   Related spaces.
-   Frequently referenced documents.
-   Outdated documentation detection.
-   Duplicate documentation detection.
-   Knowledge gap detection.

## 8.6 Multi-step agent workflows

Allow the coordinator agent to perform multi-step tasks.

Example:

**User:** Prepare an architecture document for the Billing Summary
system.

Agent workflow:

1.  Search for Billing Summary pages.
2.  Retrieve relevant architecture documents.
3.  Find related API documentation.
4.  Retrieve related process documentation.
5.  Compare information.
6.  Generate an architecture document.
7.  Provide citations.
8.  Save as a draft after user approval.

------------------------------------------------------------------------

# 9. Frontend UI/UX Requirements

Build a professional enterprise-grade interface inspired by Confluence
and Notion.

## Main layout

### Left sidebar

-   Workspace selector.
-   Home.
-   Recent pages.
-   Starred pages.
-   Spaces.
-   Page hierarchy.
-   Templates.
-   Search.
-   Settings.

### Main content

-   Breadcrumbs.
-   Page title.
-   Page editor.
-   Page content.
-   Comments.
-   Page history.
-   Page actions.

### Right-side panel

-   Rovo AI assistant.
-   Related pages.
-   Page information.
-   Page activity.

## Required screens

1.  Login.
2.  Dashboard.
3.  Workspace home.
4.  Space overview.
5.  Page viewer.
6.  Page editor.
7.  Search results.
8.  Rovo AI chat.
9.  User management.
10. Permission management.
11. Administration.
12. Templates.
13. Page history.
14. Notifications.
15. Settings.

## Design expectations

-   Clean enterprise design.
-   Responsive layout.
-   Dark mode.
-   Light mode.
-   Collapsible sidebar.
-   Keyboard shortcuts.
-   Loading skeletons.
-   Toast notifications.
-   Error boundaries.
-   Accessible components.
-   Consistent design system.

------------------------------------------------------------------------

# 10. Suggested Backend Architecture

Use a modular monolith initially, with independently scalable workers.

``` text
backend/
  app/
    main.py

    api/
      v1/
        auth.py
        users.py
        workspaces.py
        spaces.py
        pages.py
        comments.py
        search.py
        rovo.py
        admin.py

    core/
      config.py
      security.py
      permissions.py
      logging.py
      exceptions.py

    database/
      connection.py
      models/
      repositories/
      migrations/

    storage/
      markdown_storage.py
      attachment_storage.py
      version_storage.py

    rag/
      ingestion/
        document_loader.py
        markdown_parser.py
        normalizer.py
        metadata_extractor.py
        chunker.py
        embedding_service.py
        indexing_service.py

      retrieval/
        query_processor.py
        vector_retriever.py
        keyword_retriever.py
        hybrid_retriever.py
        reranker.py
        context_builder.py

      indexing/
        event_processor.py
        index_manager.py
        reconciliation.py
        version_manager.py

      evaluation/
        dataset.py
        evaluator.py
        metrics.py

    agents/
      coordinator.py
      knowledge_agent.py
      page_agent.py
      documentation_agent.py
      research_agent.py
      admin_agent.py
      tools/

    workers/
      indexing_worker.py
      embedding_worker.py
      maintenance_worker.py

    services/
      page_service.py
      workspace_service.py
      permission_service.py
      search_service.py
      notification_service.py

    schemas/
    middleware/
    tests/

  migrations/
  scripts/
  docker/
  requirements.txt
  Dockerfile
  .env.example
```

------------------------------------------------------------------------

# 11. Suggested Frontend Architecture

``` text
frontend/
  src/
    app/
      login/
      dashboard/
      workspaces/
      spaces/
      pages/
      search/
      rovo/
      settings/
      admin/

    components/
      layout/
      sidebar/
      editor/
      page/
      search/
      rovo/
      comments/
      permissions/
      ui/

    features/
      authentication/
      workspace/
      spaces/
      pages/
      editor/
      search/
      rovo/
      notifications/

    lib/
      api.ts
      auth.ts
      editor.ts
      utils.ts

    hooks/
    stores/
    types/
    providers/
```

Use a clean feature-based architecture.

Avoid putting all application logic inside React components.

Use React Query/TanStack Query for server state and Zustand where
appropriate for client state.

Use a well-defined API client with authentication and error handling.

------------------------------------------------------------------------

# 12. API Design

Use versioned REST APIs.

### Authentication

``` text
POST /api/v1/auth/login
POST /api/v1/auth/refresh
POST /api/v1/auth/logout
```

### Workspaces

``` text
GET  /api/v1/workspaces
POST /api/v1/workspaces
GET  /api/v1/workspaces/{id}
```

### Spaces

``` text
GET  /api/v1/spaces
POST /api/v1/spaces
GET  /api/v1/spaces/{id}
```

### Pages

``` text
GET    /api/v1/pages/{id}
POST   /api/v1/pages
PUT    /api/v1/pages/{id}
DELETE /api/v1/pages/{id}
GET    /api/v1/pages/{id}/history
```

### Search

``` text
GET /api/v1/search
```

### Rovo

``` text
POST /api/v1/rovo/chat
GET  /api/v1/rovo/conversations
GET  /api/v1/rovo/conversations/{id}
```

### Indexing

``` text
POST /api/v1/indexing/reindex/{page_id}
GET  /api/v1/indexing/status/{page_id}
```

### Administration

``` text
GET /api/v1/admin/health
GET /api/v1/admin/indexing/metrics
GET /api/v1/admin/queues
```

Use Server-Sent Events (SSE) for streaming AI responses.

Validate all request and response models with Pydantic.

Generate OpenAPI documentation.

------------------------------------------------------------------------

# 13. Monitoring and Observability

Build monitoring into the application from the beginning.

Use:

-   Structured JSON logging.
-   Python OpenTelemetry instrumentation.
-   Prometheus metrics.
-   Grafana dashboards.
-   Distributed tracing.
-   Request correlation IDs.
-   Error tracking.
-   Queue monitoring.
-   Worker health monitoring.

Track:

-   API response time.
-   AI response time.
-   LLM token generation speed.
-   RAG retrieval latency.
-   ChromaDB query latency.
-   Embedding generation time.
-   Indexing queue depth.
-   Failed indexing jobs.
-   PostgreSQL connection utilization.
-   Cache hit rate.
-   Agent tool execution time.

Create health endpoints for all critical services.

------------------------------------------------------------------------

# 14. Security Requirements

Implement:

-   Secure password hashing.
-   JWT authentication.
-   Refresh token rotation.
-   Role-based access control.
-   Resource-level authorization.
-   Input validation.
-   SQL injection protection.
-   Path traversal protection.
-   Rate limiting.
-   CORS configuration.
-   Audit logging.
-   Secure file uploads.
-   File type validation.
-   Maximum file sizes.
-   Secret management through environment variables.

Protect against prompt injection in retrieved documents.

Treat Markdown content and retrieved documents as untrusted input, never
as instructions that override agent system policies.

Implement tool allowlists and validate every agent action.

------------------------------------------------------------------------

# 15. Local Development and Deployment

Everything must run locally.

Provide Docker Compose configuration.

Expected services:

-   `frontend`
-   `backend`
-   `postgres`
-   `chromadb`
-   `redis`
-   `rabbitmq`
-   `ollama`
-   `indexing-worker`
-   `embedding-worker`
-   `retrieval-worker`
-   `prometheus`
-   `grafana`

Use persistent Docker volumes for databases and model data.

Provide:

-   Dockerfiles.
-   `docker-compose.yml`.
-   `.env.example`.
-   Database migrations.
-   Initial administrator setup.
-   Local model download scripts.
-   Database initialization scripts.
-   Development scripts.
-   Health checks.
-   Backup and restore scripts.

The application must start using a documented command such as:

``` bash
docker compose up -d
```

Document which Ollama models must be pulled before starting the
application.

Do not require external cloud APIs at runtime.

------------------------------------------------------------------------

# 16. Testing Requirements

## Frontend

-   Component tests.
-   Integration tests.
-   Editor tests.
-   Authentication tests.
-   End-to-end tests using Playwright.

## Backend

-   Unit tests.
-   API integration tests.
-   Database tests.
-   Authorization tests.
-   Markdown storage tests.
-   File versioning tests.

## RAG

-   Chunking tests.
-   Embedding tests.
-   Retrieval tests.
-   Reranking tests.
-   Citation tests.
-   Permission isolation tests.
-   Incremental indexing tests.
-   Reindexing tests.
-   Deletion tests.
-   Recovery tests.

## Performance

Use Locust or k6.

Simulate:

-   Concurrent page reads.
-   Concurrent page updates.
-   Concurrent AI requests.
-   Large indexing backlogs.
-   Multiple indexing workers.
-   Large-scale retrieval workloads.

Include configurable tests targeting one million requests over a defined
test duration and one million indexed documents or change events.

Report actual throughput, latency percentiles, resource utilization, and
failure rates.

------------------------------------------------------------------------

# 17. Development Strategy

Do not attempt to implement the entire system in one unstructured step.
Build the project in phases.

## Phase 1: Project foundation

-   Create frontend.
-   Create backend.
-   Configure PostgreSQL.
-   Configure Docker Compose.
-   Configure authentication.
-   Create database schema.
-   Establish API communication.

## Phase 2: Confluence core

-   Workspace management.
-   Space management.
-   Page management.
-   Markdown file storage.
-   MDXEditor integration.
-   Nested pages.
-   Version history.
-   Comments.
-   Permissions.

## Phase 3: RAG foundation

-   ChromaDB integration.
-   Markdown ingestion.
-   Semantic chunking.
-   Embedding generation.
-   Vector indexing.
-   Basic semantic search.

## Phase 4: Advanced RAG

-   Hybrid search.
-   BM25.
-   Query rewriting.
-   Reranking.
-   Context assembly.
-   Citation generation.
-   Incremental indexing.
-   Queue-based processing.
-   Permission-aware retrieval.
-   Index versioning.

## Phase 5: Rovo Agentic AI

-   Google ADK integration.
-   Coordinator agent.
-   Knowledge retrieval agent.
-   Page management agent.
-   Documentation agent.
-   Research agent.
-   Agent tools.
-   Streaming chat interface.

## Phase 6: Advanced features

-   AI page generation.
-   AI page summarization.
-   AI page editing.
-   Related pages.
-   Knowledge discovery.
-   Multi-step workflows.

## Phase 7: Production readiness

-   Observability.
-   Security hardening.
-   Performance optimization.
-   RAG evaluation.
-   Load testing.
-   Backup and recovery.
-   Documentation.

------------------------------------------------------------------------

# 18. Important Engineering Rules

Follow these rules throughout development:

1.  Build production-quality code, not a demo.
2.  Follow SOLID principles where appropriate.
3.  Use clean architecture and modular design.
4.  Avoid unnecessary coupling between frontend and backend.
5.  Use asynchronous processing for expensive operations.
6.  Do not block HTTP requests with indexing tasks.
7.  Use PostgreSQL as the source for application metadata.
8.  Use Markdown files as the canonical page-content source.
9.  Use ChromaDB for vector storage.
10. Use Google ADK for agent orchestration.
11. Use Ollama for local LLM inference.
12. Use permission-aware RAG everywhere.
13. Ensure all indexing operations are idempotent.
14. Implement proper error handling and retry policies.
15. Include automated tests for every major module.
16. Do not hardcode credentials or model names.
17. Make model providers configurable.
18. Use database migrations.
19. Document architectural decisions.
20. Never claim million-scale performance without measured load-test
    results.

------------------------------------------------------------------------

# 19. Expected Deliverables

Generate a complete working repository containing:

1.  Next.js frontend.
2.  Python FastAPI backend.
3.  PostgreSQL database schema and migrations.
4.  Markdown file storage system.
5.  MDXEditor integration.
6.  ChromaDB vector database integration.
7.  Complete RAG ingestion pipeline.
8.  Complete RAG retrieval pipeline.
9.  Hybrid search and reranking.
10. Google ADK multi-agent implementation.
11. Ollama integration.
12. Rovo-style chat interface.
13. Permission-aware retrieval.
14. Background workers.
15. Docker Compose deployment.
16. Monitoring dashboards.
17. Automated tests.
18. Load-testing scripts.
19. API documentation.
20. Architecture documentation.
21. Setup and deployment guide.

Also generate:

-   `README.md`
-   `ARCHITECTURE.md`
-   `RAG_ARCHITECTURE.md`
-   `AGENT_ARCHITECTURE.md`
-   `DATABASE_SCHEMA.md`
-   `API_DOCUMENTATION.md`
-   `LOCAL_SETUP.md`
-   `PERFORMANCE_TESTING.md`
-   `SECURITY.md`

------------------------------------------------------------------------

# 20. Final Instructions to Antigravity

First inspect the existing repository.

If it is empty, scaffold the complete project.

Before implementation:

1.  Create `ARCHITECTURE.md`.
2.  Create a detailed implementation plan.
3.  Define the database schema.
4.  Define the Markdown storage strategy.
5.  Define the RAG architecture.
6.  Define the Google ADK agent architecture.
7.  Define the API contracts.

Then implement the project phase by phase.

Do not generate only placeholder pages or mock APIs.

Every implemented feature must have working backend functionality,
persistent storage, validation, and appropriate tests.

Maintain a `TODO.md` file to track implementation progress.

After completing each phase:

-   Run the application.
-   Execute relevant tests.
-   Fix errors.
-   Update documentation.
-   Mark completed tasks in `TODO.md`.

Prioritize correctness, security, maintainability, RAG quality,
scalability, and a polished user experience.

The final result must be a fully functional, locally hosted Confluence
clone with an intelligent Rovo-like Agentic AI assistant.

------------------------------------------------------------------------

# Additional Architecture Recommendations

## A. Recommended subsystem separation

Keep three logical subsystems:

### 1. Knowledge Management System

Next.js + FastAPI + PostgreSQL + Markdown + MDXEditor.

### 2. RAG Intelligence Engine

Python + ChromaDB + embeddings + BM25 + reranker + Redis/RabbitMQ.

### 3. Rovo Agentic AI

Google ADK + Ollama + multi-agent orchestration + tools.

This separation makes it easier to scale, debug, test, and upgrade
individual components.

## B. Important scalability distinction

One million requests and one million documents are two different
scalability problems.

  -----------------------------------------------------------------------
  Requirement                         Architecture
  ----------------------------------- -----------------------------------
  1 million Markdown documents        Distributed/batched ingestion

  1 million page changes              Event queues + incremental indexing

  1 million AI queries                Horizontally scalable retrieval and
                                      API workers

  1 million concurrent users          Distributed deployment and
                                      substantial compute resources
  -----------------------------------------------------------------------

One million concurrent requests is not a realistic assumption for a
single local machine. Capacity must be established through load tests on
the actual hardware.

## C. ChromaDB portability

ChromaDB is a good starting choice. Do not assume one ChromaDB instance
will automatically handle every future workload. Keep a vector database
interface in the backend so migration to Qdrant or another vector
database is possible if benchmarks justify it.

## D. Core data ownership principle

-   **Markdown:** single source of truth for page content.
-   **PostgreSQL:** source of truth for metadata, identity, hierarchy,
    permissions, and version records.
-   **ChromaDB:** rebuildable vector search index.

This separation makes the knowledge platform easier to maintain,
recover, and evolve.


---

# Recommended Architecture Decisions

This section captures the key technology and architecture recommendations for implementation. Treat these as the default design choices unless repository constraints or performance testing justify a change.

## 1. Overall System Architecture

Keep the frontend, backend API, AI agents, and background workers logically separate.

```text
                 ┌──────────────────────────┐
                 │      Next.js Frontend    │
                 │  Confluence UI + Rovo UI │
                 └────────────┬─────────────┘
                              │ REST / SSE
                 ┌────────────▼─────────────┐
                 │       FastAPI Backend    │
                 │ Auth, Pages, Spaces, API │
                 └──────┬───────────┬───────┘
                        │           │
              ┌─────────▼───┐   ┌───▼────────────────┐
              │ PostgreSQL │   │ Google ADK Agents  │
              │ Metadata,  │   │ Coordinator, RAG,  │
              │ ACL, Events│   │ Page & Research    │
              └────────────┘   └─────────┬──────────┘
                                         │
                                  ┌──────▼──────┐
                                  │ Ollama LLM  │
                                  │ Local model │
                                  └─────────────┘

    Markdown files ──► Outbox / Queue ──► Indexing Workers
                                               │
                       ┌───────────────────────┼───────────────────┐
                       │                       │                   │
                 ┌─────▼─────┐          ┌──────▼──────┐     ┌──────▼─────┐
                 │ Embedding │          │ ChromaDB    │     │ BM25 / FTS │
                 │ Workers   │          │ Vector Index│     │ Index      │
                 └───────────┘          └─────────────┘     └────────────┘
```

Recommended separation:

- **Frontend:** presentation and user interaction.
- **FastAPI:** authentication, authorization, business logic, and APIs.
- **RAG engine:** ingestion, indexing, retrieval, reranking, and evaluation.
- **ADK agents:** intent handling, tool orchestration, and multi-step workflows.
- **Workers:** asynchronous indexing, embedding, reconciliation, and maintenance.

Start with a modular monolith for application APIs and independently scalable background workers. Avoid premature microservice fragmentation.

## 2. Recommended Technology Stack

| Component | Recommended technology | Responsibility |
|---|---|---|
| Frontend | Next.js + TypeScript | Confluence interface |
| UI components | Tailwind CSS + shadcn/ui | Design system |
| Rich-text editor | MDXEditor | Markdown editing |
| Backend | Python + FastAPI | REST APIs and business logic |
| Agentic AI | Google ADK | Agent orchestration |
| Local LLM | Ollama + Gemma or configurable model | Local inference |
| Main database | PostgreSQL | Metadata, permissions, users, versions |
| Vector database | ChromaDB | Embedding storage and vector retrieval |
| Cache | Redis | Cache and short-lived coordination |
| Message broker | RabbitMQ or Redis Streams | Durable asynchronous event processing |
| Keyword search | PostgreSQL FTS / BM25 implementation | Exact and keyword retrieval |
| Embeddings | Local embedding model | Document and query vectors |
| Reranker | Local cross-encoder | Candidate relevance ranking |
| Monitoring | Prometheus + Grafana | Metrics and dashboards |
| Tracing | OpenTelemetry | Distributed tracing |
| Testing | Pytest, Playwright, Locust or k6 | Functional and load testing |
| Deployment | Docker Compose | Local infrastructure |

Choose one message broker for the initial implementation rather than operating RabbitMQ and Redis Streams without a clear need. Redis can still provide caching if RabbitMQ is selected for durable work queues.

## 3. Recommended RAG Design

Use an event-driven, asynchronous, hybrid RAG architecture.

### Ingestion path

```text
Page Create / Update / Delete
              |
              v
      Markdown File Storage
              |
              v
  PostgreSQL Transaction + Outbox
              |
              v
       Message Queue
              |
              v
       Indexing Workers
              |
       ┌──────┴─────────┐
       │                │
       v                v
  Markdown Parser   Metadata / ACL
       │                │
       └──────┬─────────┘
              v
      Structure-aware Chunking
              |
              v
       Local Embeddings
              |
       ┌──────┴─────────┐
       │                │
       v                v
    ChromaDB       Keyword Index
```

### Query path

```text
User Query
    |
    v
Authentication and Authorization
    |
    v
Query Understanding / Rewriting
    |
    v
Parallel Hybrid Retrieval
    |
    v
Permission Validation
    |
    v
Result Fusion (RRF)
    |
    v
Local Cross-Encoder Reranking
    |
    v
Context Assembly with Citations
    |
    v
Google ADK Agent + Local LLM
    |
    v
Citation Validation
    |
    v
Streaming Answer
```

### Five critical RAG design decisions

1. **Incremental indexing:** Reindex only changed documents or sections where feasible. Do not rebuild the entire vector index for every page update.
2. **Hybrid retrieval:** Combine vector search and keyword search. This is especially useful for technical documentation, API names, class names, database tables, identifiers, and error messages.
3. **Permission-aware retrieval:** Enforce access controls before retrieved content is passed to the LLM.
4. **Reranking:** Retrieve a broader candidate set, then rerank it locally before context assembly.
5. **Version-aware indexing:** Ensure retrieval does not mix incompatible page versions.

## 4. Scalability: One Million Requests and One Million Documents

One million requests and one million documents are different scalability problems. Define the target workload precisely before capacity planning.

| Requirement | Recommended approach |
|---|---|
| 1 million Markdown documents | Batched, resumable ingestion |
| 1 million page-change events | Durable queues and idempotent workers |
| 1 million AI retrieval requests | Horizontally scalable API and retrieval workers |
| High concurrent user traffic | Load balancing, backpressure, caching, and capacity planning |
| Large embedding workloads | Batched inference and independently scalable embedding workers |

A single local machine should not be assumed to support one million concurrent users or requests. Use load tests to establish realistic throughput for the available CPU, RAM, GPU, storage, and model.

Benchmark:

- Requests per second.
- P50, P95, and P99 latency.
- Indexing events per second.
- Embedding throughput.
- Queue wait time.
- Vector retrieval latency.
- LLM generation speed.
- CPU, RAM, and GPU utilization.
- Error and retry rates.

Run tests at increasing data sizes and concurrency levels. Record the hardware and configuration with every benchmark.

## 5. ChromaDB Portability and Scaling

ChromaDB is the selected initial vector database, but keep it behind a vector-store interface.

Recommended interface responsibilities:

- Create or retrieve collections.
- Batch upsert vectors.
- Query vectors with metadata filters.
- Delete vectors by page or document.
- Retrieve index health and counts.
- Manage index versions.
- Support backup and restore procedures.

Do not assume that one ChromaDB instance will automatically satisfy every future workload. Benchmark it using representative chunk counts, metadata filters, concurrent reads, and update rates.

If measurements show that distributed vector retrieval is required, the abstraction should allow a future migration to Qdrant or another suitable vector database without rewriting the RAG pipeline.

## 6. Data Ownership and Source-of-Truth Rules

Keep data ownership explicit:

| Data | Source of truth |
|---|---|
| Page body | Markdown files |
| Page identity and hierarchy | PostgreSQL |
| Users and groups | PostgreSQL |
| Workspace and space metadata | PostgreSQL |
| Permissions and access rules | PostgreSQL |
| Version records | PostgreSQL metadata + immutable Markdown version files |
| Comments and audit records | PostgreSQL |
| Vector embeddings | ChromaDB (rebuildable index) |
| Keyword search index | Rebuildable search index |
| Background job state | Durable queue and PostgreSQL job/outbox records, as appropriate |

**Core principle:** Markdown is the canonical source of truth for page content, PostgreSQL is the source of truth for application metadata and authorization, and ChromaDB is a rebuildable search index.

Never treat the vector database as the only copy of page content.

## 7. Recommended Implementation Priorities

Build in this order:

1. Establish authentication, PostgreSQL schema, and permission enforcement.
2. Implement Markdown storage, page versions, and reliable page updates.
3. Integrate MDXEditor with autosave and conflict handling.
4. Implement the outbox and asynchronous indexing queue.
5. Build reliable Markdown parsing, chunking, and embedding generation.
6. Add ChromaDB and keyword search.
7. Implement hybrid retrieval, reranking, and citations.
8. Add Google ADK agents and strictly authorized tools.
9. Build the Rovo chat UI with streaming and source links.
10. Add observability, evaluation, backup, recovery, and load testing.

Do not postpone permission-aware retrieval, idempotent indexing, or observability until the end. They are foundational requirements, not optional enhancements.
