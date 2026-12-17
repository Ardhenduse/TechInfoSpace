# TechInfoSpace — Performance & Load Testing Guide

TechInfoSpace includes a Locust benchmark suite (`load-tests/locustfile.py`) and RAG evaluation harness (`ai-engine/ai_engine/evaluation/`) to validate API throughput, OCC write safety, brokerless outbox lag, and retrieval quality.

---

## 1. Capacity Target Clarifications

Always distinguish the three 1M dimensions when benchmarking:

1. **1,000,000 Stored Documents**: Storage, PostgreSQL index size, and ChromaDB HNSW vector/metadata footprint.
2. **1,000,000 Document Events**: Brokerless PostgreSQL `outbox_events` queue ingestion + `SELECT ... FOR UPDATE SKIP LOCKED` worker throughput + embedding cache hit ratio.
3. **1,000,000 Retrieval Queries**: Read-path QPS across `/api/v1/search`, PostgreSQL full-text search, ChromaDB KNN queries, and Redis rate-limiter overhead.

---

## 2. Scale Profiles

| Profile | Scale | Typical Usage | Recommended Duration / Users |
| :--- | :--- | :--- | :--- |
| `1k` | 1,000 docs / events | Local developer smoke benchmark | 10 users, 1–2 min |
| `10k` | 10,000 docs / events | Single-node workstation baseline | 25–50 users, 5 min |
| `100k` | 100,000 docs / events | Multi-worker outbox & ChromaDB stress test | 50–100 users, 15 min |
| `1m` | 1,000,000 docs / requests | Distributed / sustained endurance window | 100–300 users across workers |

---

## 3. Running Locust (`load-tests/locustfile.py`)

Install Locust into the virtual environment if not already installed:

```powershell
.\.venv\Scripts\pip.exe install locust
```

`TechInfoSpaceUser` (`load-tests/locustfile.py`) simulates:
- Authenticated registration/login and initial workspace/space/page seed
- Weighted page reads (`GET /api/v1/pages/{id}`, weight `5`)
- Hybrid search (`GET /api/v1/search?mode=hybrid`, weight `3`)
- OCC-aware page updates (`PUT /api/v1/pages/{id}` with `expected_version` and `409 Conflict` handling, weight `1`)
- Optional Rovo AI chat calls when `LOADTEST_INCLUDE_ROVO=true` (`POST /api/v1/rovo/chat`)

Run headless against a running backend (`http://localhost:8000`):

```powershell
# 1k smoke run
.\.venv\Scripts\locust.exe -f load-tests/locustfile.py --headless -u 10 -r 2 -t 60s --host http://localhost:8000

# 10k baseline run (with Rovo disabled to measure pure platform + hybrid search throughput)
$env:LOADTEST_INCLUDE_ROVO="false"
.\.venv\Scripts\locust.exe -f load-tests/locustfile.py --headless -u 50 -r 10 -t 5m --host http://localhost:8000
```

> **Note on Rate Limiting**: For high-QPS synthetic load tests, adjust `RATE_LIMIT_RPM` and `ROVO_RATE_LIMIT_RPM` in `.env` so test traffic is not intentionally throttled with `429 RATE_LIMIT_EXCEEDED`.

---

## 4. Observability During Benchmarks

Enable the monitoring profile to inspect HTTP RPS, latency histograms (`techinfospace_http_request_duration_seconds`), RAG retrieval duration (`techinfospace_rag_retrieval_seconds`), and outbox depth (`techinfospace_outbox_pending_events`):

```powershell
docker compose --profile monitoring up -d prometheus grafana
```

- Prometheus: `http://localhost:9090` (scrapes `/metrics`)
- Grafana: `http://localhost:3001` (auto-provisioned **TechInfoSpace Overview** dashboard)

---

## 5. Offline RAG Quality Evaluation

Evaluate retrieval precision/recall/MRR/NDCG with the test suite or evaluation runner in `ai-engine`:

```powershell
cd ai-engine
..\.venv\Scripts\pytest.exe -v tests/test_hybrid_rerank_and_eval.py
```

---

## 6. Benchmark Recording Template

Record measured results honestly alongside the exact hardware profile (do not extrapolate unmeasured tiers):

| Run Date | Profile | CPU / RAM / GPU | Backend + Workers | p50 Latency | p95 Latency | Peak RPS | Error Rate | Outbox Drain Lag |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| _TBD_ | `1k` | _e.g. 12c / 32GB / local Ollama_ | 1 backend, 1 worker | _ms_ | _ms_ | _req/s_ | _%_ | _s_ |
| _TBD_ | `10k` | _TBD_ | _TBD_ | _ms_ | _ms_ | _req/s_ | _%_ | _s_ |
| _TBD_ | `100k` | _TBD_ | _TBD_ | _ms_ | _ms_ | _req/s_ | _%_ | _s_ |
| _TBD_ | `1m` | _TBD_ | _TBD_ | _ms_ | _ms_ | _req/s_ | _%_ | _s_ |
