# 03: Recursive multi-file crawl + Markdown parsing + config-driven document_type

**What to build:** Ingestion grows from one hand-picked PDF to the full PolicyCenter corpus — all 46 PDFs plus the Markdown files already present under `Schema Editor/` — discovered by a recursive crawl at arbitrary folder depth. `document_type` is resolved via a folder-name → document_type config mapping rather than logic hardcoded to one file or one product, keeping the path product-agnostic for a future ClaimCenter corpus.

**Blocked by:** 02 (PDF ingestion → pgvector → cited query)

**Status:** ready-for-agent

- [ ] Ingestion crawler recursively walks a product root at arbitrary folder depth
- [ ] All 46 PolicyCenter PDFs are discovered and ingested
- [ ] Markdown files under `Schema Editor/` are discovered and ingested via a dedicated Markdown parser
- [ ] `document_type` is resolved via a folder-name → document_type config mapping, not hardcoded per-file logic
- [ ] A query can return results sourced from more than one document and more than one document_type
