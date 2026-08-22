# 03: Recursive crawl + canonical Markdown artifacts + config-driven document_type

**What to build:** Ingestion grows from one hand-picked PDF to the full PolicyCenter corpus — all 46 PDFs plus the Markdown files already present under `Schema Editor/` — discovered by a recursive crawl at arbitrary folder depth. Ingestion has two ordered phases: it first materializes every source document into a persisted, human-readable canonical Markdown artifact, then chunks, embeds, and writes those artifacts. PDFs are text-extracted into that artifact; existing Markdown sources are brought through the same canonical-document path. Vector writes are bounded batches so a large document cannot exceed the PostgreSQL parameter limit. `document_type` is resolved via a folder-name → document_type config mapping rather than logic hardcoded to one file or one product, keeping the path product-agnostic for a future ClaimCenter corpus.

**Blocked by:** 02 (PDF ingestion → pgvector → cited query)

**Status:** ready-for-agent

- [x] Ingestion crawler recursively walks a product root at arbitrary folder depth
- [x] All 46 PolicyCenter PDFs are discovered and ingested
- [x] Each PDF is text-extracted and persisted as a readable canonical Markdown artifact before chunking or embedding
- [x] Existing Markdown files under `Schema Editor/` enter the same canonical-document path and are retained as readable Markdown artifacts
- [x] Canonicalization completes for every discovered document before the first embedding request is made
- [x] Chunking and embedding consume the persisted canonical Markdown artifact, not transient PDF-extraction text
- [ ] Vector upserts are bounded below PostgreSQL's bind-parameter limit for large documents
- [x] Re-embedding an already extracted document does not require reopening or re-parsing its original PDF
- [x] `document_type` is resolved via a folder-name → document_type config mapping, not hardcoded per-file logic
- [x] A query can return results sourced from more than one document and more than one document_type
