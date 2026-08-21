# 08: Idempotent re-ingestion

**What to build:** Running ingestion again against a corpus that hasn't changed does not create duplicate chunks or rows, and re-ingesting an updated document replaces its old chunks rather than appending new ones alongside the stale ones.

**Blocked by:** 03 (recursive crawl & Markdown parsing)

**Status:** ready-for-agent

- [ ] Running ingestion twice against an unchanged corpus does not create duplicate chunks or rows
- [ ] Chunks are upserted by `chunk_id` (and/or content checksum), so an updated document's re-ingestion replaces its old chunks rather than appending new ones alongside them
- [ ] A test ingests the same fixture twice and asserts row/chunk counts are unchanged on the second run
