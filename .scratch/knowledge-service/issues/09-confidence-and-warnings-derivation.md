# 09: Confidence + warnings derivation

**What to build:** The query response's `confidence` field is computed from real retrieval signal — top result score, score spread across returned results, and whether any returned result is OCR-derived — instead of being hardcoded or absent. OCR-derived results in a response trigger a corresponding `warnings` entry.

**Blocked by:** 04 (per-page OCR fallback), 06 (metadata filters on query), 07 (hybrid lexical + semantic retrieval)

**Status:** needs-triage

- [x] `confidence` in the query response is computed from top result score, score spread across returned results, and presence of any OCR-derived (`extraction_method: "ocr"`) result — not hardcoded and not based on LLM self-reporting
- [x] Results containing at least one OCR-derived chunk produce a `warnings` entry noting it
- [x] Confidence and warnings logic is covered by isolated unit tests against the fake `VectorStore`, independent of a real database
- [x] A full-stack test confirms the same confidence/warnings behavior end-to-end through the real API and pgvector

## Comments

- Added the retrieval-level `assess_retrieval(matches, search_mode)` module. It uses separate, documented score thresholds for semantic cosine similarity and hybrid RRF, then uses the top-two score spread to reserve `HIGH` for a clearly separated top result.
- OCR-derived evidence adds a caller-visible warning and conservatively reduces confidence by one level. Filter-miss warnings remain additive.
- Tests cover fake-store semantic evidence, RRF-scale regression (`0.032786` is no longer incorrectly `LOW`), OCR downgrade/warning, near ties, and a real pgvector-to-HTTP request using a dedicated dropped-after-test table.
