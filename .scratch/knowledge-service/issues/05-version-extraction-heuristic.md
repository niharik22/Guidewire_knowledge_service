# 05: Version extraction heuristic

**What to build:** Ingestion attempts to determine a document's `version` from its content or filename instead of always leaving it at the "unknown" default from ticket 02/03. Where no version signal exists, the chunk still explicitly records `"unknown"` rather than a guess.

**Blocked by:** 03 (recursive crawl & Markdown parsing)

**Status:** ready-for-agent

- [ ] Ingestion attempts to extract a `version` value from each document's content or filename using a heuristic
- [ ] Documents where no version can be determined get `version: "unknown"` rather than a guess or blank value
- [ ] At least one real corpus document with an extractable version-like signal (e.g. a release-notes or update-guide doc) is verified to populate a non-"unknown" version
