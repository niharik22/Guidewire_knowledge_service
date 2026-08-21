# 09: Async HTTP ingestion trigger

**What to build:** `POST /v1/knowledge/documents` lets an operator trigger ingestion over HTTP instead of only via the CLI. It returns immediately with a job acknowledgment while the same ingestion pipeline runs in the background, so a large ingestion run never ties up the HTTP request.

**Blocked by:** 08 (idempotent re-ingestion)

**Status:** ready-for-agent

- [ ] `POST /v1/knowledge/documents` accepts a `product` and returns immediately with `{product, status: "accepted", job_id, documents_queued}`
- [ ] The actual ingestion pipeline (same code path as the CLI) runs asynchronously after the response is returned
- [ ] Triggering ingestion via this endpoint and then querying once processing completes returns results equivalent to CLI-triggered ingestion
- [ ] A request while a job is in flight doesn't block or corrupt the in-progress run
