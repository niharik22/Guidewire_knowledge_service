# 08: Neighbouring-chunk context expansion for synthesis

**What to build:** After hybrid retrieval selects its ranked anchor chunks, the retrieval service builds bounded context windows around the strongest anchors before a synthesis agent sees them. Each window can include adjacent chunks from the same document and page/section, so a sentence split at a chunk boundary is not presented to the LLM without its continuation. This is a retrieval-layer operation: the LLM receives prepared evidence and never performs its own search.

**Blocked by:** 07 (hybrid lexical + semantic retrieval)

**Status:** needs-triage

- [x] The retrieval service distinguishes public ranked anchor results from the internal evidence context prepared for synthesis
- [x] For each selected anchor, adjacent chunks from the same `document_id` and page/section can be fetched in deterministic source order; context never crosses into a different document
- [x] Overlapping neighbouring chunks are merged or deduplicated so repeated overlap text is not needlessly sent to the LLM
- [x] Expansion has explicit per-anchor and total character/token budget limits, with anchors retained before lower-ranked neighbouring material when the budget is exhausted
- [x] The public `results` API contract remains the ranked anchor list and preserves its existing `max_results` meaning; expanded neighbours are not silently presented as additional ranked search results
- [x] The synthesis input contains the bounded evidence windows with complete citations for every included chunk/page
- [x] A question whose answer spans two adjacent chunks supplies both chunks to the synthesis context, while an unrelated nearby page/section is excluded
- [x] Isolated tests cover ordering, document boundaries, overlap removal, and budget exhaustion using the in-memory fake; an API-level test proves `include_answer: false` does not trigger context expansion or an LLM call

**Out of scope:** Changing chunk size, re-embedding the corpus, adding an LLM/cross-encoder reranker, or changing the caller-facing query-response schema.

## Comments

- Implemented an `EvidenceContextBuilder` retrieval module. Its small `prepare(anchors)` interface returns ranked anchors separately from bounded, cited, source-ordered evidence windows; an oversized strongest anchor is visibly truncated before lower-ranked material is considered. Ticket 12 can pass those windows to the synthesizer without giving an LLM access to retrieval or Postgres.
- Added persisted `chunk_index` source metadata. Existing vector rows acquire it on their next normal re-ingestion; Ticket 10 reuses their existing embeddings for this metadata-only update, so no document is re-embedded or sent to OpenRouter again.
- The API response remains unchanged. Since Ticket 12 owns synthesis invocation, Ticket 8 deliberately does not prepare context for a request that has no answer phase; the API-level `include_answer: false` test prevents that request path from reading document records.
