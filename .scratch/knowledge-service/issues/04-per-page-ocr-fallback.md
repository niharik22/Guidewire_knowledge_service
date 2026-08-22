# 04: Per-page OCR fallback

**What to build:** During ingestion, any PDF page whose extracted text falls below a length threshold is automatically routed through OCR instead of being skipped or silently indexed as empty. Chunks produced from an OCR'd page are tagged `extraction_method: "ocr"` so the (small, real) OCR-derived subset stays auditable downstream.

**Blocked by:** 03 (recursive crawl & Markdown parsing)

**Status:** ready-for-human

- [x] During ingestion, any page whose extracted text length falls under a configured threshold is routed through OCR instead of being skipped
- [x] Chunks produced from an OCR'd page record `extraction_method: "ocr"`; all others record `"text"`
- [ ] Running ingestion against the full PolicyCenter corpus produces OCR'd chunks for the known low-text pages (~54 pages) and text-extracted chunks for the rest
- [x] No page is silently dropped for having too little extractable text

## Comments

- 2026-08-22: Implemented and verified locally and in Docker. Canonical-only verification rebuilt 50 PolicyCenter documents without calling the embedding provider and found 51 OCR-marked pages. Of those, 43 blank/cover-style pages emitted an explicit `ocr_no_text` warning rather than being silently dropped. The final vector-ingestion check remains for the operator because it makes OpenRouter embedding requests.
