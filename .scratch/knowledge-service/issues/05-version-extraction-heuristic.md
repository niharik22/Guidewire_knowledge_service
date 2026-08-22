# 05: Version extraction heuristic

**What to build:** Ingestion attempts to determine a document's `version` from its content or filename instead of always leaving it at the "unknown" default from ticket 02/03. Where no version signal exists, the chunk still explicitly records `"unknown"` rather than a guess.

**Blocked by:** 03 (recursive crawl & Markdown parsing)

**Status:** ready-for-human

- [x] Ingestion attempts to extract a `version` value from each document's content or filename using a heuristic
- [x] Documents where no version can be determined get `version: "unknown"` rather than a guess or blank value
- [ ] At least one real corpus document with an extractable version-like signal (e.g. a release-notes or update-guide doc) is verified to populate a non-"unknown" version

## Comments

- Implemented version extraction with conservative precedence: explicit `Release:`/`Product Release:` text, then document title, then filename. Ambiguous documents remain `unknown`.
- Verified the existing `canonical-documents/PolicyCenter/Integ/CloudAPI-Developer.pdf.md` artifact resolves to `2026.07.0` without an embedding-provider call.
- Human follow-up: run incremental PolicyCenter ingestion and query a known document to verify this extracted value has populated the existing database. This applies metadata to existing vectors and should not call the embedding provider for unchanged chunks.
