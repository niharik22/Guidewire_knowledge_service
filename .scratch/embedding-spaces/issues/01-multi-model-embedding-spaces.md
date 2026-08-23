# 01: Multi-model embedding-space registry and isolated pgvector storage

**What to build:** Replace the single model-bound `knowledge_chunks.embedding` design with canonical chunk storage plus a persistent embedding-space registry and isolated fixed-dimension vector storage. Ingestion, backfill, and query must target exactly one space identified by provider/model/version/dimensions/input profile. This enables OpenRouter, OpenAI, or future compatible provider adapters to coexist in one database without comparing incompatible vectors.

**Blocked by:** 02 (PDF ingestion → pgvector → cited query)

**Status:** ready-for-agent

- [ ] Create model-independent canonical chunk storage and migrate the existing chunk metadata/text out of the model-bound vector row without duplicating source chunks per model
- [ ] Create an immutable embedding-space registry with provider, model, model version (or `unknown`), dimensions, input profile, and active/default state; never store credentials in it
- [ ] Create fixed-dimension pgvector storage/indexing that is isolated by embedding space; equal dimensions alone must not permit cross-space search
- [ ] Update the `VectorStore` contract and pgvector adapter so every upsert/query names its embedding space
- [ ] Update ingestion to write to an explicit selected space and add a backfill mode that embeds stored canonical chunk text without invoking crawler/parser code
- [ ] Update query to resolve an explicit `embedding_space_id` or configured default, embed the question with the same space, search only that space, and return resolved space/provider/model metadata
- [ ] Return a clear error for unknown, unavailable, unpopulated, or dimension-mismatched spaces; never silently fall back to a different model
- [ ] Migrate existing persisted vectors to a registered legacy space, with an explicit operational path for re-indexing if their model identity is not trustworthy
- [ ] Add fake-space tests proving cross-space isolation, same-space query embedding, parser-free backfill, and clear failure modes
- [ ] Keep real-provider calls out of the default suite; add only opt-in integration coverage for configured providers
