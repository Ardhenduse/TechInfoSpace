# Load Tests (`load-tests/`)

Configurable Locust benchmarks for TechInfoSpace:
- **1,000 docs / events**: Quick local smoke benchmark
- **10,000 docs / events**: Workstation baseline
- **100,000 docs / events**: Multi-worker outbox + ChromaDB scaling test
- **1,000,000 docs / retrieval requests**: Distributed/sustained load window

See [../docs/PERFORMANCE_TESTING.md](../docs/PERFORMANCE_TESTING.md) for run commands and hardware reporting requirements.
