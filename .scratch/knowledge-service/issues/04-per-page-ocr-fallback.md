# 04: Per-page OCR fallback

**What to build:** During ingestion, any PDF page whose extracted text falls below a length threshold is automatically routed through OCR instead of being skipped or silently indexed as empty. Chunks produced from an OCR'd page are tagged `extraction_method: "ocr"` so the (small, real) OCR-derived subset stays auditable downstream.

**Blocked by:** 03 (recursive crawl & Markdown parsing)

**Status:** ready-for-agent

- [ ] During ingestion, any page whose extracted text length falls under a configured threshold is routed through OCR instead of being skipped
- [ ] Chunks produced from an OCR'd page record `extraction_method: "ocr"`; all others record `"text"`
- [ ] Running ingestion against the full PolicyCenter corpus produces OCR'd chunks for the known low-text pages (~54 pages) and text-extracted chunks for the rest
- [ ] No page is silently dropped for having too little extractable text
