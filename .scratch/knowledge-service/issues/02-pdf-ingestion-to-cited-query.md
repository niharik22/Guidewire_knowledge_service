# 02: PDF ingestion → pgvector → cited query (one file, one product, no filters)

**What to build:** The first true tracer bullet through the whole system. Given one real PolicyCenter PDF, running the ingestion pipeline parses it, chunks it with full metadata, embeds each chunk via one concrete (real) embedding adapter, and writes it to pgvector. A question answerable from that PDF, sent to `POST /v1/knowledge/query`, returns ranked results with full chunk text and complete citation metadata. This proves the entire pipeline wires together end to end before any breadth (more files, filters, OCR) is added.

**Blocked by:** 01 (service scaffold & provider abstractions)

**Status:** ready-for-agent

- [ ] Ingestion command accepts a single PDF (or a one-file corpus) and runs it through the pipeline end to end
- [ ] PDF text is extracted from the real text layer; section titles/page numbers come from the PDF's outline/bookmarks where available
- [ ] Each chunk carries `document_id`, `title`, `product`, `document_type`, `version` ("unknown" for now), `section`, `page`, `chunk_id`, `source_path`, `checksum`, `extraction_method: "text"`
- [ ] Chunks are embedded via one concrete `EmbeddingClient` adapter (e.g. OpenAI) wired against the abstraction from ticket 01 — the provider choice is swappable, not locked in
- [ ] Chunks are written to pgvector via the `VectorStore` adapter
- [ ] `POST /v1/knowledge/query` with a question answerable from the ingested PDF returns at least one result with full chunk text and complete citation metadata
