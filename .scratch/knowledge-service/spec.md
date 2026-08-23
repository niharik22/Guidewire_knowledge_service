Status: ready-for-agent

# Knowledge Service (MVP)

## Problem Statement

Root-cause investigations (and future consumers) need to know what a Guidewire product's documentation says the system *should* do, not just what a Jira ticket claims happened or what the code actually does. Today there is no programmatic way to ask a technical question against the PolicyCenter documentation corpus (46 PDFs plus a handful of Markdown guides, thousands of pages) and get back a trustworthy, cited answer scoped to the right product, document type, and version. Without this, every investigation requires a human to manually search PDFs, and any AI-assisted reasoning about "documented behavior" has no way to back its claims with a page/section reference.

## Solution

A standalone, Dockerized Knowledge Service exposing an HTTP API. It ingests a structured documentation corpus (PDF and Markdown) through an offline batch pipeline — crawl, parse (with per-page OCR fallback), chunk, attach metadata, embed, store in Postgres+pgvector — and serves a query endpoint that filters by metadata, ranks by vector similarity, and returns cited source chunks. A first-class (not deferred) LLM synthesis step can optionally compose the retrieved chunks into a single prose answer, toggleable per request and by a service-level kill switch. The service is built product-agnostic from day one — PolicyCenter is the only product ingested now, but nothing in the code assumes it's the only one, so ClaimCenter can be added later as a data change, not a code change. The service speaks HTTP only; no MCP server or client is part of this build.

## User Stories

1. As an operator, I want to run a batch ingestion command against a product's documentation root, so that its PDFs and Markdown files are parsed, chunked, and indexed before the service starts serving queries.
2. As an operator, I want ingestion to be idempotent, so that re-running it after adding or updating a document doesn't create duplicate chunks.
3. As an operator, I want the folder-to-`document_type` mapping to live in a config file, so that adding a new document category doesn't require a code change.
4. As an operator, I want `product` to be derived purely from the top-level folder name, so that onboarding ClaimCenter later is a matter of adding a `ClaimCenter/` folder, not editing ingestion logic.
5. As a developer, I want the ingestion crawler to walk the corpus recursively regardless of folder depth, so that both a two-level PDF path and a three-level Markdown path (e.g. inside a `Schema Editor/` subfolder) are discovered and ingested the same way.
6. As a developer, I want PDF text extracted via the PDF's real text layer and outline/bookmarks, so that page numbers and section titles are accurate without guesswork.
7. As a developer, I want any PDF page whose extracted text falls below a length threshold to automatically fall through to OCR, so that the small number of image-heavy or cover pages are still indexed instead of silently skipped.
8. As an operator, I want every chunk to record whether it came from text extraction or OCR, so that OCR-derived (noisier) evidence can be audited or down-weighted later.
9. As a developer, I want Markdown files parsed by a dedicated loader, so that the documentation already living outside PDF form is ingested from day one, not treated as a future gap.
10. As an operator, I want a document's `version` extracted heuristically from its content or filename with an explicit `"unknown"` fallback, so that missing version data is visible rather than silently blank.
11. As a developer, I want each chunk to carry `document_id`, `title`, `product`, `document_type`, `version`, `section`, `page`, `chunk_id`, `source_path`, `checksum`, and `extraction_method`, so that every retrieved result can be traced back to an exact source location.
12. As a developer, I want chunking to be page/heading-aware with a bounded size and overlap, so that retrieved chunks are coherent and don't split a concept across a hard boundary.
13. As an operator, I want to trigger ingestion for a product either via a CLI script or via an HTTP endpoint, both running the same pipeline code, so that the initial corpus load and later incremental additions use one consistent path.
14. As a caller, I want `POST /v1/knowledge/documents` to return immediately with a job acknowledgment rather than blocking until ingestion finishes, so that a large ingestion run doesn't tie up an HTTP request for minutes.
15. As a caller, I want to send a natural-language question with optional `product`/`document_type`/`version` filters to `POST /v1/knowledge/query`, so that I get answers scoped to the right documentation subset.
15a. As a caller, I want queries to combine exact lexical matches with semantic matches, so that API names and error codes remain findable without losing natural-language retrieval.
15b. As a caller, I want a synthesized answer to receive neighbouring evidence chunks when the answer crosses a chunk boundary, so that it can remain grounded without broadening its search arbitrarily.
15c. As a caller, I want an overly long question rejected clearly before an embedding-provider call, so that provider model limits do not become an opaque external error or an avoidable cost.
16. As a caller, I want each result to include the full chunk text (not a truncated snippet), so that I can see the actual documented behavior without a follow-up fetch.
17. As a caller, I want each result to include its citation metadata (`document_id`, `title`, `product`, `document_type`, `version`, `section`, `page`, `chunk_id`), so that I can point back to the exact source when using this as evidence.
18. As a caller, I want a response-level `confidence` derived from retrieval signal (top score, score spread, presence of OCR-derived results), so that I'm not relying on an LLM's self-reported confidence.
19. As a caller, I want a `warnings` array on the response, so that I'm told explicitly when results are OCR-derived, when a filter matched nothing and was relaxed, or other caveats about the evidence I'm receiving.
20. As a caller, I want to opt into a synthesized prose `answer` field via an `include_answer` request flag (default true), so that I can get either a single composed answer or just raw ranked citations depending on my use case.
21. As an operator, I want a service-level `SYNTHESIS_ENABLED` kill switch, so that I can disable all LLM synthesis calls for a deployment regardless of what individual callers request.
22. As a developer, I want the embedding provider behind a swappable `EmbeddingClient` abstraction, so that the concrete provider (OpenAI or otherwise) can change without touching ingestion or retrieval logic.
23. As a developer, I want the LLM synthesis provider behind a swappable `LLMClient` abstraction, so that the concrete model/provider can change without touching the synthesis-invocation logic.
24. As a developer, I want the vector store behind a `VectorStore` abstraction with a pgvector-backed implementation, so that retrieval logic doesn't depend directly on Postgres specifics.
25. As a developer, I want an in-memory fake `VectorStore` implementation, so that filter/rank/confidence logic can be unit tested without a real database.
26. As a developer, I want deterministic fake `EmbeddingClient` and `LLMClient` implementations, so that tests are fast and reproducible without calling a real external API.
27. As an operator, I want the entire service (API + Postgres/pgvector) runnable via Docker Compose, so that it can be started and tested locally with one command.
28. As an operator, I want structured logs with a request correlation ID on every query and ingestion run, so that failures and slow requests can be traced.
29. As a future consumer (e.g. an RCA Orchestrator), I want to call this service over plain HTTP with a stable JSON contract, so that I can integrate it without adopting any service-specific client library or protocol.
30. As a developer, I want no code path that branches on a specific product name (e.g. `"PolicyCenter"`), so that the service stays genuinely product-agnostic rather than only nominally so.
31. As an operator, I want metadata-only, structured generation-usage events for documentation-synthesizer calls, with an optional server-owned cost ceiling, so that I can observe and deliberately control LLM spending without exposing documentation or answers in audit data.

## Implementation Decisions

- **Service shape**: standalone FastAPI service, Dockerized, own `docker-compose.yml` (Postgres+pgvector + the service). HTTP is the only contract this service exposes; no MCP client or server is built as part of this spec.
- **Ingestion timing**: ingestion is an explicit, offline/async batch operation — never implicit at service startup, never lazy at query time. Two triggers (CLI script, and `POST /v1/knowledge/documents`) invoke the same underlying ingestion pipeline. The HTTP trigger is async: it returns a job acknowledgment (`status: "accepted"`, `job_id`) rather than blocking for the duration of parsing/OCR/embedding.
- **Corpus discovery**: the ingestion crawler recursively walks a product root at arbitrary depth. Only two path-derived metadata fields are required: `product` (top-level folder) and `document_type` (the folder directly under product, resolved via a config-driven folder-name → document_type mapping, not hardcoded logic). Anything deeper in the path becomes `title`/`section` metadata extracted from the document itself.
- **Parsing**: PDF parsing uses the PDF's real text layer plus its outline/bookmark structure for page numbers and section titles. Markdown files are parsed by a separate, dedicated loader. Both paths are exercised by real corpus data (PDFs and the `Schema Editor/` Markdown docs both already exist in the source corpus).
- **OCR fallback**: per-page, not per-document. Any page whose extracted text length falls below a threshold is routed through OCR instead of the file being skipped or OCR'd wholesale. Each chunk records `extraction_method: "text" | "ocr"`.
- **Version extraction**: heuristic, from document content or filename, with an explicit `"unknown"` fallback rather than a guess.
- **Metadata schema** (per chunk): `document_id`, `title`, `product`, `document_type`, `version`, `section`, `page`, `chunk_id`, `source_path`, `checksum`, `extraction_method`.
- **Chunking**: page/heading-aware, bounded target size with overlap, deterministic `chunk_id` generation (so re-ingestion can upsert by id rather than duplicate).
- **Provider abstractions**: three swappable `Protocol`-based abstractions — `EmbeddingClient`, `LLMClient`, `VectorStore` — each with a real adapter (embedding provider TBD/pluggable; pgvector for the store) and a fake/deterministic adapter used in tests. No concrete embedding or LLM provider is locked in by this spec; the abstraction is the deliverable, with one working adapter wired in to prove it end-to-end.
- **Synthesis agent is first-class**: the `documentation-synthesizer` agent is implemented as part of this build, not deferred. It is invoked when `include_answer: true` on the query request (default `true`). A service-level `SYNTHESIS_ENABLED` environment variable acts as a hard override, independent of the per-request flag. When synthesis doesn't run (flag false, or kill switch on), `answer` is `null` and the rest of the response is unaffected.
- **Confidence model**: derived from retrieval signal — top result score, score spread across results, and whether any returned result has `extraction_method: "ocr"` — not from LLM self-reported confidence.
- **Hybrid retrieval**: after metadata filtering, a retrieval service combines lexical candidates from PostgreSQL full-text search and semantic candidates from pgvector using reciprocal-rank fusion. Both indexes and chunk metadata remain in the same Postgres database; lexical retrieval never calls an embedding or LLM provider.
- **Synthesis context expansion**: after retrieval selects ranked anchors, it may prepare bounded windows of adjacent chunks from the same document/page/section for synthesis. This does not change the public ranked-results response or grant the LLM database/search access.
- **Generation usage audit and optional cost ceiling**: every dispatched `LLMClient` call emits a metadata-only structured log event; Ticket 16 does not persist generation usage in Postgres. Provider-reported prompt/completion tokens and billed cost are retained when available, while rate-card estimates are explicitly distinct. `SYNTHESIS_MAX_OUTPUT_TOKENS` and `SYNTHESIS_TIMEOUT_SECONDS` are always-on safety settings. `GENERATION_LIMITS_ENABLED` defaults to `false` and only enables an optional, configured generation cost ceiling; a blocked synthesis call returns retrieval results with `answer: null` and a warning rather than failing the query. Prompt-size policy remains Ticket 15.
- **API contract — `POST /v1/knowledge/query`**:
  - Request: `question` (string), `filters` (`product`, `document_type`, `version`, all optional), `max_results` (int), `include_answer` (bool, default `true`).
  - Response: `question`, `filters` (echoed), `results[]` (each with `chunk_id`, `document_id`, `title`, `product`, `document_type`, `version`, `section`, `page`, `score`, `extraction_method`, `text` — full chunk text, not a snippet), `answer` (nullable string), `confidence` (`HIGH`/`MEDIUM`/`LOW`, retrieval-signal-derived), `warnings[]` (strings — e.g. OCR-derived results present, filter relaxed).
  - Before an embedding call, the service validates the supplied question against a server-owned, model-aware input-size limit. The active embedding adapter declares its hard limit through `max_input_bytes` (the current OpenRouter LFM adapter declares 400 UTF-8 bytes); an optional startup-only `QUERY_MAX_INPUT_BYTES` can tighten that limit but never enlarge it. An oversized question receives a clear `400` response; the rejected question text is never written to logs or usage events. This validation limit is distinct from Ticket 14's operation-wide audit/budget controls.
- **API contract — `POST /v1/knowledge/documents`**:
  - Request: `product` (string, matches a corpus root).
  - Response: `product`, `status: "accepted"`, `job_id`, `documents_queued` (`null` on immediate acknowledgement; the background preflight logs the eventual count).
- **Product-agnostic discipline**: no code branches on a specific product's name. `product` flows through the folder-mapping config, the metadata schema, the vector store's filterable column, and the API filter purely as data. Adding ClaimCenter later means adding a `ClaimCenter/` corpus folder (and, if its categories differ, a config entry) — no code change.

## Testing Decisions

Good tests here assert on external behavior — API response shape/content, ingested chunk metadata, retrieval ranking and filtering outcomes — not on internal implementation details like the exact SQL issued or raw embedding vector values.

Two seams, both used:

1. **Full-stack seam**: enter through the FastAPI `TestClient` hitting the real app (`/v1/knowledge/query`, `/v1/knowledge/documents`), with a **real Postgres+pgvector** underneath (not mocked — metadata filtering and vector-similarity ranking are core behavior worth proving against the real store), a **fake `EmbeddingClient`** (deterministic, e.g. hash-derived vectors, so ranking is reproducible without a real embedding API call), and a **fake `LLMClient`** (deterministic canned answer text, so `include_answer`/`SYNTHESIS_ENABLED` behavior is testable without a real, nondeterministic LLM call). This seam covers: ingestion correctness (crawl, parse, chunk, metadata assignment, OCR-fallback triggering on low-text pages, idempotent re-ingestion), and query correctness (metadata filtering, ranking, citation completeness, confidence derivation, warnings, synthesis toggling).
2. **Isolated retrieval-unit seam**: call the retrieval module directly (no HTTP, no real database) against a **fake in-memory `VectorStore`** plus the fake `EmbeddingClient`. This covers filter/rank/confidence logic in fast, fully isolated unit tests.
- Real-provider tests (an actual embedding API call, an actual LLM call) are out of the default suite — at most one thin test per provider, explicitly marked/skipped by default (e.g. `@pytest.mark.integration`), to avoid flaky or costly CI runs.
- No prior art exists in this repo (greenfield) — these are the first tests and establish the pattern for what follows.

## Out of Scope

- MCP server/client adapter for this service (HTTP only for this spec; an MCP wrapper may be added later as a separate, additive layer).
- LLM/cross-encoder reranking and vector-index performance tuning (hybrid lexical + semantic retrieval is in scope; these remain additive follow-up work).
- Actually ingesting ClaimCenter documentation (the contracts and code must support it; no ClaimCenter documents are ingested as part of this spec).
- The RCA Orchestrator or any other consuming service's integration code.
- Any human-facing UI or dashboard as part of this baseline MVP. The additive
  Demo Console follow-up is Ticket 17. Its detailed, linked design reference
  is `.scratch/knowledge-service/demo-console-spec.md`.
- Authentication/authorization on the API — not addressed by this spec; flagged as a gap to resolve before any non-local deployment.
- Filesystem watching or automatic re-ingestion on document changes — ingestion is always explicitly triggered.
- A `GET /v1/knowledge/documents/{job_id}` ingestion-status endpoint — useful, but not committed as part of this spec.
- Choosing and locking in a concrete embedding/LLM provider — the abstraction is in scope; a specific provider decision is not.

## Further Notes

- **Version 1 follow-up — Demo Console (Ticket 17):** a local, same-origin,
  query-only demonstration page is planned as an additive follow-up after the
  API MVP. It remains part of this Knowledge Service roadmap; see
  `.scratch/knowledge-service/demo-console-spec.md` for the settled UI design
  and `.scratch/knowledge-service/issues/17-demo-console.md` for the
  implementation checklist.

- Corpus reality check (done during design): the current PolicyCenter corpus is 46 PDFs totaling 10,242 pages; only 54 pages (0.5%) came back near-empty on text extraction, confirming OCR fallback is a small per-page edge case, not a bulk requirement.
- At least one inspected PDF has real PDF outline/bookmark entries (e.g. "Fundamentals of Gosu rules") usable directly as `section` metadata — reduces reliance on heading-detection heuristics for at least part of the corpus.
- The corpus already includes Markdown files (`PolicyCenter/Config/Schema Editor/*.md`), so the Markdown parsing path is exercised by real data, not a hypothetical future format.
- This repository is not yet a git repository, which is why the local-markdown issue tracker (`.scratch/`) was chosen during `/setup-matt-pocock-skills` rather than GitHub/GitLab.
