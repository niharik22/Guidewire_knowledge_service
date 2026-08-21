# 01: Service scaffold & provider abstractions

**What to build:** A running service skeleton — Docker Compose brings up Postgres+pgvector and the FastAPI app together, with a health check confirming both are alive. The three swappable provider abstractions (`EmbeddingClient`, `LLMClient`, `VectorStore`) exist as Protocols, each with a deterministic fake implementation usable in tests with no network or real-database dependency. Config loads from environment variables, and requests/ingestion runs emit structured logs with a correlation ID. This is a prefactor ticket — it unblocks every feature ticket that follows but delivers no end-user-visible feature on its own.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `docker compose up` starts Postgres+pgvector and the FastAPI service together
- [ ] A health-check endpoint responds once both are up
- [ ] `EmbeddingClient`, `LLMClient`, and `VectorStore` are defined as swappable Protocols
- [ ] Each Protocol has a deterministic fake implementation usable in tests without any network call
- [ ] Service configuration (DB connection, provider selection, `SYNTHESIS_ENABLED`, etc.) loads from environment variables
- [ ] Requests and ingestion runs emit structured logs carrying a request/run correlation ID
