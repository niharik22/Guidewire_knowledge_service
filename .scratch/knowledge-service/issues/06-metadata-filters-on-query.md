# 06: Metadata filters on query

**What to build:** `POST /v1/knowledge/query` actually applies `filters.product`, `filters.document_type`, and `filters.version` to narrow the candidate set before ranking, instead of ranking across the whole corpus regardless of the filters supplied. A filter combination matching nothing is surfaced via `warnings` rather than returning a silent empty result.

**Blocked by:** 03 (recursive crawl & Markdown parsing)

**Status:** ready-for-agent

- [ ] `POST /v1/knowledge/query` applies `filters.product`, `filters.document_type`, and `filters.version` to narrow candidates before ranking, when provided
- [ ] Omitted filters don't restrict the candidate set
- [ ] A filter combination matching zero chunks is detected and reported (see warnings below) rather than silently returning an empty result set with no explanation
- [ ] `warnings` includes an entry when a filter was relaxed or matched nothing
- [ ] Isolated unit tests exercise filter behavior against the fake `VectorStore` from ticket 01, without a real database
