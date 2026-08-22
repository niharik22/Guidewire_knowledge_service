# 06: Metadata filters on query

**What to build:** `POST /v1/knowledge/query` actually applies `filters.product`, `filters.document_type`, and `filters.version` to narrow the candidate set before ranking, instead of ranking across the whole corpus regardless of the filters supplied. A filter combination matching nothing is surfaced via `warnings` rather than returning a silent empty result.

**Blocked by:** 03 (recursive crawl & Markdown parsing)

**Status:** needs-triage

- [x] `POST /v1/knowledge/query` applies `filters.product`, `filters.document_type`, and `filters.version` to narrow candidates before ranking, when provided
- [x] Omitted filters don't restrict the candidate set
- [x] A filter combination matching zero chunks is detected and reported (see warnings below) rather than silently returning an empty result set with no explanation
- [x] `warnings` includes an entry when a filter was relaxed or matched nothing
- [x] Isolated unit tests exercise filter behavior against the fake `VectorStore` from ticket 01, without a real database

## Comments

- Implemented optional AND-combined filters. A missing or `null` `filters` object, `{}`, or `null` fields leaves the corpus unrestricted.
- A supplied filter combination that matches no chunks returns an empty result list and `"No chunks matched the supplied metadata filters."`; caller filters are never relaxed.
- Maintainer follow-up: review and accept the completed implementation; exercise the endpoint against the running PolicyCenter service if operational confirmation is desired.
