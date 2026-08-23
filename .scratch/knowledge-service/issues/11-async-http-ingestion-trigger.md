# 11: Async HTTP ingestion trigger

**What to build:** `POST /v1/knowledge/documents` lets an operator trigger ingestion over HTTP instead of only via the CLI. It returns immediately with a job acknowledgment while the same ingestion pipeline runs in the background, so a large ingestion run never ties up the HTTP request. Source documents are mounted read-only outside the Docker image; generated canonical Markdown is mounted separately and persists across container replacement.

**Blocked by:** 10 (idempotent re-ingestion)

**Status:** needs-triage

- [x] `POST /v1/knowledge/documents` accepts a `product` and returns immediately with `{product, status: "accepted", job_id, documents_queued: null}`; the actual count is calculated and logged by background preflight rather than delaying the acknowledgement
- [x] The actual ingestion pipeline (same code path as the CLI) runs asynchronously after the response is returned
- [x] Triggering ingestion via this endpoint and then querying once processing completes returns results equivalent to CLI-triggered ingestion
- [x] A request while a job is in flight doesn't block or corrupt the in-progress run
- [x] Docker Compose mounts a caller-chosen source root at `/documents` read-only and a separate persistent canonical-artifact root at `/canonical-documents`; neither corpus is baked into the image
- [x] Document and chunk identities use a portable product-relative source path, and existing absolute-path rows migrate in place without re-embedding so a restored database can be incrementally updated from another laptop

## Comments

- The first implementation returned a correct API acknowledgement in tests, but a live container could not find `PolicyCenter`: the Docker image deliberately contains only application code and Compose had not mounted the corpus. This ticket now configures `DOCUMENTS_ROOT=/documents` and `CANONICAL_DOCUMENTS_ROOT=/canonical-documents`, with host paths selected through non-secret `KNOWLEDGE_DOCUMENTS_DIR` and `KNOWLEDGE_CANONICAL_DOCUMENTS_DIR` Compose variables.
- Raw PDFs/source Markdown remain outside the image and are mounted read-only. The service may write only the separately mounted canonical Markdown directory. This supports adding documents later without rebuilding or republishing the image.
- `documents_queued` is `null` in the immediate `202` response. Computing an exact recursive count synchronously contradicted the requirement that large-corpus acknowledgement not block. The background job performs the same preflight count and emits it in `ingestion_job_preflight_completed`; a job-status endpoint remains intentionally out of scope.
- Earlier vectors used an absolute source path for `document_id` and `chunk_id`. That would duplicate records after moving a Postgres dump from a host path to Docker's `/documents` path. New records instead use logical values such as `PolicyCenter/Config/guide.md`. `PgvectorStore.ensure_schema()` performs a one-time, per-vector-table migration of legacy rows that have source order, preserving their embeddings while updating `source_path`, `document_id`, and `chunk_id`.
- Verified with focused API/ingestion tests, a real local pgvector migration test, Docker Compose configuration validation, and the full deterministic suite/type checking. A live Docker `PolicyCenter` ingestion remains an operator-approved final check because, although unchanged content should reuse vectors, a changed source could send content to the configured embedding provider. Commit and final review evidence will be added after completion.
