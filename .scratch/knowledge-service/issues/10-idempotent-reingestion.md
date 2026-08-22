# 10: Idempotent re-ingestion

**What to build:** Running ingestion again against a corpus that hasn't changed makes no embedding-provider calls and does not create duplicate chunks or rows. Re-ingesting an updated document embeds and replaces only its new or changed chunks, removes its stale chunks, and leaves every other document untouched. This behavior is provider-neutral: it applies to whichever `EmbeddingClient` and embedding space (provider + model + dimensions) are active.

**Blocked by:** 03 (recursive crawl & Markdown parsing)

**Status:** ready-for-human

- [x] Running ingestion twice against an unchanged corpus does not create duplicate chunks or rows
- [x] The second unchanged ingestion makes zero `EmbeddingClient` calls and zero vector writes
- [x] An updated document embeds and upserts only its new or changed chunks; unchanged chunks reuse their existing vectors without a provider call
- [x] Stale chunks from an updated document are removed without affecting any other document
- [x] The active embedding space (provider + model + dimensions) scopes this comparison, so changing embedding space performs the necessary fresh embedding without mixing incompatible vectors
- [x] A test ingests the same fixture twice and asserts row/chunk counts are unchanged on the second run

## Comments

- 2026-08-22: Implemented provider-neutral incremental synchronization. It compares desired chunks with the active embedding space's existing vectors, sends only new/changed text to the `EmbeddingClient`, reuses existing vectors when only metadata changes, and removes stale chunks per document. Verified with the in-memory fake and a real pgvector temporary-table test; no external embedding-provider call was made.
