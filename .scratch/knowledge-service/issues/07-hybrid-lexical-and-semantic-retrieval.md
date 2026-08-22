# 07: Hybrid lexical + semantic retrieval

**What to build:** After metadata filtering, `POST /v1/knowledge/query` can retrieve candidates through two complementary channels: semantic nearest-neighbor search from the existing `VectorStore`, and lexical full-text search from PostgreSQL over the same chunk text. The caller selects `search_mode: "semantic" | "hybrid"` per request; omitted mode defaults to `semantic` in application code, not an environment variable. Hybrid mode merges the two candidate lists with reciprocal-rank fusion (RRF), deduplicates by `chunk_id`, and returns one cited, ranked result list. This keeps the current Postgres+pgvector deployment as the only data store: there is no separate search service and no LLM reranker.

**Blocked by:** 06 (metadata filters on query)

**Status:** needs-triage

- [x] A `LexicalSearchStore` Protocol and deterministic in-memory fake are introduced alongside the existing `VectorStore`; the API/retrieval service depends on the protocols, not PostgreSQL-specific SQL
- [x] The PostgreSQL adapter maintains a generated or maintained full-text `tsvector` representation of each chunk's `text` and a GIN index suitable for lexical queries
- [x] The lexical query uses the same `product`, `document_type`, and `version` filters as semantic retrieval; omitted filters do not restrict either candidate set
- [x] A query runs both channels independently: only semantic retrieval embeds the caller's question; lexical retrieval makes no embedding or LLM call
- [x] The retrieval service takes a bounded candidate set from each channel, merges duplicate `chunk_id` values, and applies deterministic reciprocal-rank fusion into the public result `score`
- [x] Exact identifier/term queries (for example, API names or error codes) can surface lexical matches even when vector similarity alone would not rank them highly
- [x] Natural-language/paraphrase queries can still surface semantic matches when no lexical terms match
- [x] If either channel returns no candidates, results from the other channel are returned normally; this is not an error and does not relax caller filters
- [x] Each final result preserves the existing full text and citation metadata contract; no caller-facing second result type is introduced
- [x] Isolated tests cover lexical-only, semantic-only, overlapping, and metadata-filtered candidate sets using the fakes; a PostgreSQL integration test proves the GIN-backed lexical path and the merged result ordering
- [x] The request supports `search_mode` values `semantic` and `hybrid`, defaults to `semantic`, echoes the selected mode in the response, and logs it without using a system environment variable

**Out of scope:** An LLM/cross-encoder reranker, changing embedding providers or dimensions, a separate search database, and HNSW/vector-index tuning. Those remain additive performance/quality work after hybrid retrieval is measured on the full corpus.

## Comments

- Implemented hybrid retrieval with protocol-backed semantic and lexical adapters, deterministic RRF, and structured candidate-count logging. Existing vector tables are upgraded at service startup with a generated `search_vector` column and GIN index; no re-embedding is required.
- Verified with `71 passed, 4 skipped` in the default suite, strict `mypy` on `src tests`, and `4 passed` against the local Postgres integration suite with `RUN_PGVECTOR_INTEGRATION=1`.
- Implementation is complete; maintainer evaluation and a live corpus query remain before broader rollout.
- Added the per-request `search_mode` switch. `semantic` is the code-level default for broad questions; callers opt into `hybrid` for exact identifiers, API names, commands, and error codes. The selected mode is returned and logged for evaluation.
