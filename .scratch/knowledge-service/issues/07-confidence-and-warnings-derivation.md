# 07: Confidence + warnings derivation

**What to build:** The query response's `confidence` field is computed from real retrieval signal — top result score, score spread across returned results, and whether any returned result is OCR-derived — instead of being hardcoded or absent. OCR-derived results in a response trigger a corresponding `warnings` entry.

**Blocked by:** 04 (per-page OCR fallback), 06 (metadata filters on query)

**Status:** ready-for-agent

- [ ] `confidence` in the query response is computed from top result score, score spread across returned results, and presence of any OCR-derived (`extraction_method: "ocr"`) result — not hardcoded and not based on LLM self-reporting
- [ ] Results containing at least one OCR-derived chunk produce a `warnings` entry noting it
- [ ] Confidence and warnings logic is covered by isolated unit tests against the fake `VectorStore`, independent of a real database
- [ ] A full-stack test confirms the same confidence/warnings behavior end-to-end through the real API and pgvector
