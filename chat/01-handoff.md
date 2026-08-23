# Knowledge Service — chat 01 handoff

## Purpose

This document lets the next chat continue the Knowledge Service work without
reconstructing the prior discussion. It records decisions and verified runtime
state; the authoritative requirements and acceptance criteria remain in the
[spec](../.scratch/knowledge-service/spec.md) and individual issue files.

## Product in one paragraph

This is a local, Dockerized FastAPI knowledge service for Guidewire product
documentation. It preserves raw PDFs/Markdown, materializes readable canonical
Markdown, chunks and embeds the text, stores vectors and lexical search data in
Postgres/pgvector, and exposes cited HTTP retrieval. It is deliberately
product-agnostic: adding another product is a corpus/configuration operation,
not a product-name branch in code.

## Important boundaries and decisions

- **Do not modify `GuidewireCloudDocs/`.** It is the raw source corpus. Canonical
  Markdown belongs in `canonical-documents/`.
- The ingestion flow is:
  `raw document -> canonical Markdown (text extraction / per-page OCR) ->
  chunks + metadata -> embedding provider -> model-specific pgvector table`.
- Canonical Markdown is an intentional reusable, human-readable artifact. It is
  generated before vectorization so the corpus does not need to be reparsed or
  OCR'd just because embeddings are changed.
- Product is derived from the supplied product root's top-level folder, and is
  **case-sensitive**. Example: `GuidewireCloudDocs/PolicyCenter` produces
  `PolicyCenter`. Document type derives from the configured first child folder.
- The ingestion pipeline is incremental. Unchanged chunks reuse their existing
  embeddings; changed/new chunks are embedded; stale chunks for the changed
  document are deleted. Re-running the same corpus must not re-embed it.
- Embedding spaces are separated by provider/model/dimension: changing one of
  those values creates/selects a different vector table and therefore requires
  embedding into that space. Do not mix vectors of different dimensions in one
  table.
- The active concrete embedding adapter is OpenRouter (OpenAI-compatible API),
  but ingestion/retrieval depends on provider protocols. A future Claude or
  another provider should be another adapter; the surrounding pipeline is not
  provider-specific.
- `pgvector` is the Postgres extension that stores fixed-length numeric embedding
  vectors and supports nearest-neighbour search. The same Postgres database also
  holds PostgreSQL full-text (`tsvector`/GIN) data for lexical search.

## Retrieval behaviour

- `POST /v1/knowledge/query` requires `question`.
- `filters` is optional: omitted, `{}`, or `null` means unrestricted. Non-null
  `product`, `document_type`, and `version` fields are AND-combined. Filters are
  never silently relaxed; no matches returns an empty result set plus a warning.
- `search_mode` is a request field with `semantic` (the code default) or
  `hybrid`. `semantic` makes an embedding-provider call for the question and
  searches vector data. `hybrid` does that plus lexical full-text retrieval,
  then reciprocal-rank fuses/deduplicates the candidates. Lexical search itself
  does not call an embedding or LLM provider.
- The public results contain full chunk text and citation metadata. Ticket 8
  prepares neighbouring chunks only for future synthesis evidence; it does not
  expand the public result list.
- Confidence is retrieval-derived, not LLM self-assessment. It uses top score,
  score separation, and OCR evidence. The exact policy lives in
  [confidence.py](../src/knowledge_service/retrieval/confidence.py).
- The default semantic choice is a code constant, not a system environment
  variable. The caller can explicitly request hybrid per API call.

## Ingestion and corpus state observed in this chat

- PolicyCenter was ingested with OpenRouter successfully. A recent repeat run
  reported `documents_ingested: 50` and `chunks_written: 85936`; it made no
  provider calls because incremental ingestion reused embeddings and performed
  metadata/order updates. Treat that as a useful observed local state, not a
  portable fixture.
- Earlier full ingestion was initially blocked by OpenRouter's maximum batch
  item count and maximum input length. Both are handled now through batching and
  chunk bounds.
- OCR is per sparse PDF page. Canonical artifacts record extraction provenance
  and OCR threshold so a threshold change can force re-materialization. Pages
  for which OCR returns no text issue a structured warning rather than silently
  disappearing; there is no content to embed for such a page.
- Duplicated source documents had produced duplicate retrieval results. The
  correct remedy is to remove the unwanted duplicate source/canonical artifact
  (not to edit raw source in place), then run incremental ingestion so stale
  document chunks are deleted. This was applied to known PolicyCenter duplicate
  cases.

## Local runtime commands

Run these from the repository root. They do not reveal any secret.

```zsh
docker compose up -d --build
docker compose ps
curl -i http://localhost:8000/healthz

# Incremental canonicalization + vector ingestion for this product
uv run python -m knowledge_service.ingestion.cli GuidewireCloudDocs/PolicyCenter

# Example query; filters may simply be omitted
curl -s http://localhost:8000/v1/knowledge/query \
  -H 'content-type: application/json' \
  -d '{"question":"What does genExternalSchemas do?","search_mode":"hybrid"}'

# Test / static verification
PATH="/opt/homebrew/bin:$PATH" uv run pytest -q
uv run mypy src tests
```

Docker Compose provides the FastAPI service on port 8000 and PostgreSQL on
port 5432. Confirm the `vector` extension, if needed, with:

```zsh
docker compose exec db psql -U knowledge -d knowledge -tAc \
  "SELECT extname FROM pg_extension WHERE extname = 'vector';"
```

## Secrets and environment configuration

- Never read, print, commit, or paste the real OpenRouter API key. The actual
  key is configured by the user outside the repository (typically shell startup
  configuration). `.env.example` contains names only.
- macOS Terminal normally uses **zsh**, its command interpreter. `~/.zshrc` is
  read when a new interactive Terminal starts; an `export NAME=value` there
  makes a non-secret setting persistent. `source ~/.zshrc` reloads it in the
  current terminal.
- The exact OpenRouter key variable is documented in
  [.env.example](../.env.example). Do not create or request a committed `.env`.
- Ticket 14 added audit and optional guardrails. Relevant non-secret settings
  are documented in [.env.example](../.env.example), especially:
  `EMBEDDING_LIMITS_ENABLED`, query/ingestion input and call limits, and optional
  rate-card/cost ceiling fields.
- With `EMBEDDING_LIMITS_ENABLED=false`, the service is audit-only: it still
  records usage but does not reject calls based on its own configured budget.
  This cannot override a provider's own 429 rate limit or model input maximum.
- After changing environment values used by Compose, rebuild/recreate the API:

```zsh
docker compose up -d --build api
```

## Usage/cost audit interpretation

Ticket 14 is implemented. Every provider batch/retry can record a structured
usage event for ingestion or query. It intentionally excludes question text,
document text, vectors, and API keys.

- `input_tokens` is provider-reported usage when the provider supplies it.
- `estimated_input_tokens` is a conservative local pre-dispatch estimate based
  on UTF-8 byte length; it is not a tokenizer-exact count.
- `billed_cost_usd` is provider-reported cost when available. A free OpenRouter
  model may report zero.
- `estimated_cost_usd` and `rate_card_version` only appear when an operator has
  configured their own rate card; they are not fabricated from the response.

See the precise ticket and tests at
[Ticket 14](../.scratch/knowledge-service/issues/14-embedding-usage-cost-budget-audit.md).

## Completed implementation history

Use `git log --oneline` for exact changes. Key recent commits are:

| Commit | Delivered |
| --- | --- |
| `874a30d` | Ticket 11 portability safeguards for direct ingestion and restored databases |
| `936e48d` | Ticket 11 Docker-mounted corpus and portable identity support |
| `6118184` | Ticket 11 asynchronous HTTP ingestion trigger |
| `09d7c46` | Audit-only embedding-limit mode |
| `43f59ab` | Embedding usage/cost audit trail |
| `f50df21` | Retrieval confidence and warnings |
| `ad0c073` | Neighbouring chunk context expansion |
| `c1523b7` | Per-request semantic/hybrid search mode |
| `38ceac7` | Hybrid lexical + semantic retrieval |
| `42cf9e3` | Optional metadata query filters |
| `cb99c16` | Version extraction |
| `c3d2955` | Idempotent incremental re-ingestion |
| `2f868f8` | Per-page OCR fallback |

Ticket completion evidence and design decisions are in
[the issue tracker](../.scratch/knowledge-service/issues/) and
[spec](../.scratch/knowledge-service/spec.md), rather than repeated here.

## Current ticket queue and recommended order

1. **Ticket 11 — async HTTP ingestion trigger** is complete. It was verified
   in Docker with a `202` acknowledgement, a background preflight count of 50,
   and successful completion. It mounts raw documents read-only and canonical
   artifacts separately; it does not bake either corpus into the image.
2. **Ticket 12 — synthesis agent and `include_answer` toggle** is the
   recommended next implementation. It
   needs a deliberate LLM-adapter/provider configuration; it should consume only
   retrieval-provided evidence and must use a deterministic fake in tests.
3. **Ticket 13 — `SYNTHESIS_ENABLED` kill switch** immediately follows Ticket
   12, so synthesis can be disabled deployment-wide.
4. **Ticket 15 — query input-size validation** was created and intentionally
   deferred. It protects semantic/hybrid calls from overlong questions before a
   provider request. Pick the default from the active model's documented maximum
   when scheduling it; it is separate from Ticket 14 budgets.
5. The separate [embedding-space specification](../.scratch/embedding-spaces/spec.md)
   and its first issue capture the future multi-provider/model design. Schedule
   it before supporting a second live embedding model; it separates canonical
   chunks from model-specific vectors and provides parser-free backfill.

The authoritative acceptance criteria are in:

- [Ticket 11](../.scratch/knowledge-service/issues/11-async-http-ingestion-trigger.md)
- [Ticket 12](../.scratch/knowledge-service/issues/12-synthesis-agent-and-toggle.md)
- [Ticket 13](../.scratch/knowledge-service/issues/13-synthesis-kill-switch.md)
- [Ticket 15](../.scratch/knowledge-service/issues/15-query-input-size-validation.md)

## Current worktree caution

Before changing or committing anything, run `git status --short`. The worktree
may contain user-owned/unrelated tracker and `AGENTS.md` changes, including
deleted legacy-renumbered issue files. Do **not** stage or revert them
wholesale. In particular, the spec contains changes beyond the deferred Ticket
15. Use exact path/hunk staging only if a commit is requested.

## Detailed conversation chronology and rationale

This section captures the reasoning that led to the present design. It is
intentionally narrative so the next chat can understand *why* a constraint
exists, not merely find its code.

### 1. Foundation, Git, Docker, and architecture

- The repository began as a scaffold. The user asked for it to become a Git
  repository and for macOS metadata such as `.DS_Store` not to be tracked.
  Those repository hygiene changes were made early; do not re-add such files.
- The user challenged an early one-file provider design. The agreed direction
  was a genuine adapter architecture: `EmbeddingClient`, `LLMClient`, and
  `VectorStore` are protocols, fakes make tests deterministic, and real
  adapters sit in dedicated modules. This was not deferred as a monolithic
  shortcut. Real OpenRouter embedding and pgvector adapters arrived as the
  ingestion work needed them; LLM synthesis remains Ticket 12.
- A Docker build review caught an ordering bug: the image attempted to install
  the project before its `src/` package had been copied, so a clean Docker build
  could fail. Dockerfile ordering was corrected and `docker compose build` and
  `docker compose up -d` later succeeded locally.
- The Docker image `pgvector/pgvector:pg16` contains the extension binaries but
  does **not** automatically enable `vector` in each database. A startup SQL
  initializer now issues `CREATE EXTENSION IF NOT EXISTS vector`; a health check
  only proves the database can answer, whereas the extension query proves vector
  features are actually available. This distinction mattered during early
  verification.

### 2. What the fakes are, and are not

- A fake embedding client is deterministic test infrastructure. It creates
  repeatable vectors without network cost so tests can prove control flow,
  filtering, ranking and citation shape.
- It is **not** used as a claim that the deployed model creates those vectors.
  Once the service is configured for OpenRouter, OpenRouter receives the text
  and returns the real embedding. The terminal logs of successful `POST
  /api/v1/embeddings` calls confirmed that path.
- The application itself does not use the Codex/Claude model driving this chat
  for embeddings. It uses only the configured `EmbeddingClient` adapter and the
  credentials supplied to that provider.

### 3. Why canonical Markdown exists before vectors

The user explicitly wanted a universal, readable, local version of every PDF
before calling an embedding provider. The team chose canonical Markdown rather
than treating vectors as the only representation:

1. Raw PDF/Markdown stays untouched as evidence.
2. The service extracts text (and OCR where necessary) into canonical Markdown
   with source/page/section/provenance markers.
3. That Markdown can be inspected by a person, used by a non-vector workflow,
   re-chunked, or re-embedded with another model without rerunning PDF parsing
   and OCR.
4. Vector rows remain a derived index for semantic retrieval, not the sole copy
   of knowledge.

The CLI therefore has two explicit modes:

```zsh
# Step 1 only: produce/reuse canonical Markdown. No provider or vector DB work.
uv run python -m knowledge_service.ingestion.cli \
  GuidewireCloudDocs/PolicyCenter --materialize-only

# Step 2: vectorize canonical artifacts, writing only new/changed chunks.
uv run python -m knowledge_service.ingestion.cli GuidewireCloudDocs/PolicyCenter
```

`--reuse-existing-artifacts` is available when an operator intentionally wants
to re-embed existing canonical Markdown without reopening the raw documents.

### 4. OpenRouter choice, embedding spaces, and configuration

- The user did not want paid OpenAI embeddings during development and chose an
  OpenRouter-hosted free embedding model instead. The configured example is
  `liquid/lfm-2.5-embedding-350m:free`, with **1024 dimensions**.
- Store the actual key outside the repository under the variable name shown in
  [.env.example](../.env.example): `OPENROUTER_API_KEY`. Do not put a key in the
  handoff, an issue, a commit, or a pasted log.
- `EMBEDDING_PROVIDER=openrouter` and `EMBEDDING_DIMENSIONS=1024` must agree
  with that model. OpenAI or another provider/model may have a different
  dimension and cannot share a vector table with it.
- The service derives a table name from `(provider, model, dimensions)`, plus a
  stable fingerprint. It does **not** create a new table on every ingestion.
  Same identity means the same table and incremental updates; a changed identity
  selects a different table and needs a one-time ingestion into that new space.
- A hypothetical Claude/OpenAI/etc. embedding adapter follows the same
  contract: configure the adapter/model/dimension, obtain its corresponding
  table, then ingest/re-embed into that space. The parser, canonical Markdown,
  chunker, metadata, API contract and retrieval protocols should stay unchanged.

### 5. Provider failures encountered and what was changed

The user hit real OpenRouter errors while running PolicyCenter. They were useful
integration findings, not evidence that the architecture was fake:

| Observed failure | Cause | Resulting change / operating rule |
| --- | --- | --- |
| `400`: input array larger than 128 | provider batch-size cap | embedding adapter batches requests at the provider maximum |
| `400`: a chunk had 752 tokens; model maximum 512 | chunk too large for the active model | bounded the embedding input/chunk handling before dispatch |
| `500 Internal Server Error` | provider-side transient failure | retry/error path was reviewed; do not restart a corpus from scratch merely because a provider had a transient outage |
| `429 Too Many Requests` followed by a service-limit response | provider rate limit happened first, then the local auditor's behaviour was confusing | rate-limit handling was corrected so the API communicates the provider rate limit; local audit limits now have an explicit on/off switch |

One early failure stopped a sequential ingestion run, which is why not every
expected canonical folder initially appeared. This motivated an explicit
**materialize-all-first, vectorize-after** workflow. It gives the user complete
local Markdown artifacts even when a later embedding provider request fails.

### 6. OCR specifics

- Normal PDF text extraction is preferred; it gives better page/section
  provenance and avoids OCR noise.
- A sparse page (fewer than `OCR_TEXT_THRESHOLD`, default 40, extracted
  characters) falls back to Tesseract OCR per page. It is not a whole-document
  conversion.
- Each canonical artifact records the threshold and extraction method. If the
  threshold changes, unchanged source content is rematerialized so the new
  policy actually takes effect.
- The local setup required installing Tesseract (the user installed Homebrew,
  then Tesseract). Docker also includes its required OCR dependencies.
- Empty OCR output is logged as `ocr_no_text` with safe source/page metadata.
  It cannot yield a meaningful embedding, but it is observable rather than a
  silent page loss.

### 7. Duplicates, stale vectors, and safe cleanup

The user noticed two identical answers from duplicate PolicyCenter source
documents (for example, one copy labelled Config and another under Integ). This
was data duplication, not hybrid fusion inventing duplicate chunks.

- The preferred canonical taxonomy was **Integ**, not Config, for the external
  schema document.
- Deleting an unwanted duplicate raw/canonical source is an operator action and
  must be done deliberately. This agent must never edit `GuidewireCloudDocs/`.
- Once the unwanted artifact is removed, re-run incremental ingestion. Ticket
  10 ensures stale chunks belonging to that removed/changed document are
  deleted, while all other unchanged chunks keep their existing embeddings.
- The user also identified a duplicate release-notes filename, `ReleaseNotes
  (1).pdf.md`; apply the same data-cleanup principle.

### 8. Why vector, lexical, and hybrid retrieval are all present

- Plain `grep` / lexical search is cheap and strong for exact API names,
  filenames, error codes, and identifiers, but weak when a user phrases a
  concept differently from the documentation.
- Vector search is semantic: it can find related wording, but it costs one
  query embedding and can miss rare exact identifiers or rank a nearby concept
  above a literal match.
- The chosen compromise is **hybrid**, not “vector DB instead of grep.” Both
  data structures are in Postgres: pgvector for semantic candidates and a GIN
  `tsvector` index for lexical candidates. Reciprocal-rank fusion merges them
  deterministically and removes duplicate chunk IDs.
- The default is still `semantic` for predictable, simple behavior. A client
  can choose `"search_mode":"hybrid"` on a query. This was deliberately made a
  request-level choice, not a machine-wide environment setting, so experiments
  can compare modes without redeployment.
- Keep hybrid. It materially protects exact terminology while retaining semantic
  coverage. The user compared before/after results for “custom entity”; the
  system now permits that comparison per request. Quality tuning is future work,
  not a reason to remove either retrieval path.

Important present limitation: hybrid currently needs the semantic query
embedding before it completes, so a provider outage/429 can prevent a hybrid
response even though lexical results alone might have been available. This is a
reasonable future resilience improvement: independently run lexical retrieval
and choose an explicit fallback policy. It is not yet a ticket.

### 9. Retrieval evidence, answerability, and neighbouring context

- Query results expose full chunk text, not a short snippet. The user asked
  whether a future agent could answer from results such as externalized-schema
  search; the answer is generally yes when enough top chunks are passed along
  with their citations.
- A single chunk can end mid-explanation. Ticket 8 therefore adds a *private
  synthesis evidence* layer: ranked anchor chunks remain the answer's primary
  evidence, and bounded same-document/page/section neighbours can fill a
  boundary. Citation fields stay attached. It does not change API result
  ranking or let a future LLM perform new database searches.
- The user asked whether retrieval returns “enough” for an LLM. The answer
  depends on the question: direct configuration questions were well-supported;
  multi-step explanations benefit from Ticket 8 context. Ticket 12 will be the
  first implementation that actually asks an LLM to write an answer.
- Current `include_answer` defaults to `true` in the request model because it
  reflects the target contract, but **Ticket 12 is not implemented**. Current
  responses therefore still have `answer: null`; no LLM call currently happens.

### 10. Confidence and warnings

Confidence is intentionally not an LLM claiming certainty. Ticket 9 calculates
it from retrieval signal:

- semantic thresholds: HIGH at 0.80, MEDIUM at 0.50;
- hybrid thresholds: HIGH at 0.030, MEDIUM at 0.016 (RRF scores have a very
  different scale from cosine similarity);
- HIGH also requires sufficient separation from the next result (10% relative
  gap); a close second result lowers confidence;
- an OCR-derived result adds a warning and may downgrade confidence.

These are currently code constants in
[confidence.py](../src/knowledge_service/retrieval/confidence.py), not runtime
settings. A sample hybrid response with a roughly 6% first/second score gap
correctly returned `MEDIUM`; that was expected under the above policy.

### 11. Ticket 14 auditing and budget controls

The user wanted costs/tokens visible and controllable for both high-volume
ingestion and query calls. Ticket 14 is now implemented and reviewed.

- Every actual provider batch/retry gets an operation-scoped audit event with
  correlation ID, operation (`ingestion` or `query`), provider/model, input
  count, estimated input size, provider-returned usage/cost when available,
  configured-rate-card information, outcome and whether a limit applied.
- Audit events are persisted in PostgreSQL as well as structured-logged. They
  do not contain raw questions, source text, API keys, or vectors.
- A `200` OpenRouter response accompanied by `input_tokens: 9` and
  `billed_cost_usd: Decimal('0')` is a successful, provider-reported free-model
  use. It does not mean the local byte estimate (for example 32) was exact.
- Default service controls are intentionally conservative for queries and very
  high for ingestion. Their exact startup names/defaults are in
  [.env.example](../.env.example). The caller cannot override them in JSON.
- `EMBEDDING_LIMITS_ENABLED=false` disables service-enforced token/call/cost
  ceilings but keeps auditing on. It cannot remove a provider's 429, a provider
  spending/account policy, or a model's native input maximum.

### 12. Long questions: Ticket 15 is deliberately deferred

The user correctly asked what happens if a question is long. A long question
only creates a larger *query embedding*; it does not re-embed the corpus. It can
still be rejected by a model even with local Ticket 14 budgets disabled.

Ticket 15 was added to solve this cleanly: validate question size before a
semantic/hybrid provider call, return a clear `400`, log safe size metadata
only, and make the configured limit model-aware. It intentionally does not
silently truncate the question. It is deferred until the team selects the exact
safe default for the active embedding model.

### 13. ClaimCenter onboarding plan

No code change should be required solely to add ClaimCenter. When the user has
the source docs:

1. Place/add the corpus under `GuidewireCloudDocs/ClaimCenter/` using the
   configured first-level document-type folder structure.
2. Add `DOCUMENT_TYPE_MAPPING` only if ClaimCenter category folder names differ
   from the existing mapping.
3. Materialize it first if desired:
   `uv run python -m knowledge_service.ingestion.cli GuidewireCloudDocs/ClaimCenter --materialize-only`.
4. Run ordinary incremental ingestion on that root. Existing PolicyCenter
   vectors are untouched; ClaimCenter chunks carry `product: "ClaimCenter"`.
5. Query with a `product` filter when a caller knows the product, or omit the
   filter when it does not.

Before a very large paid ingestion, review Ticket 14 limits/rate card and do a
small document test first. The service supports the volume architecture, but
the provider's own rate/concurrency policy still applies.

### 14. What remains unimplemented

- **Ticket 11:** complete. `POST /v1/knowledge/documents` returns `202` with a
  job ID and `documents_queued: null`, then counts and ingests in the
  background. The preflight count and terminal outcome are structured logs; a
  job-status endpoint remains out of scope.
- **Ticket 12:** an LLM synthesizer. The `LLMClient` protocol and fake exist,
  but production LLM adapter/provider selection, answer prompting, citation
  composition and `include_answer` behavior are not yet wired.
- **Ticket 13:** deployment-level `SYNTHESIS_ENABLED` enforcement, blocked by
  Ticket 12.
- **Ticket 15:** model-aware input-size validation before a query embedding.
- The spec explicitly excludes authentication, public deployment hardening,
  automatic filesystem watching, ClaimCenter corpus ingestion as part of this
  build, and cross-encoder/LLM reranking.

## Exact source map for a new agent

| Concern | Start here |
| --- | --- |
| App creation/dependencies | [main.py](../src/knowledge_service/main.py), [dependencies.py](../src/knowledge_service/dependencies.py) |
| Configuration | [settings.py](../src/knowledge_service/config/settings.py), [.env.example](../.env.example) |
| Query HTTP contract | [query.py](../src/knowledge_service/api/query.py) |
| Semantic/hybrid switching | [retrieval factory](../src/knowledge_service/retrieval/factory.py), [mode.py](../src/knowledge_service/retrieval/mode.py), [hybrid.py](../src/knowledge_service/retrieval/hybrid.py) |
| Retrieval confidence/context | [confidence.py](../src/knowledge_service/retrieval/confidence.py), [context.py](../src/knowledge_service/retrieval/context.py) |
| Provider adapters and audit | [embeddings/](../src/knowledge_service/embeddings/) |
| Canonicalization and ingestion | [ingestion CLI](../src/knowledge_service/ingestion/cli.py), [pipeline.py](../src/knowledge_service/ingestion/pipeline.py) |
| pgvector / lexical implementation | [pgvector.py](../src/knowledge_service/vector_store/pgvector.py) |
| Tests | [tests/](../tests/) |
| Tickets and decisions | [spec](../.scratch/knowledge-service/spec.md), [issues](../.scratch/knowledge-service/issues/) |

## Verification history

At the last comprehensive local verification, the following passed:

```zsh
env -u DATABASE_URL -u EMBEDDING_PROVIDER -u EMBEDDING_DIMENSIONS \
  -u OPENROUTER_API_KEY -u OPENROUTER_EMBEDDING_MODEL \
  PATH="/opt/homebrew/bin:$PATH" uv run pytest -q
# 110 passed, 7 skipped

uv run mypy src tests
# Success: no issues in 77 source files

RUN_PGVECTOR_INTEGRATION=1 uv run pytest -q \
  tests/vector_store/test_pgvector_integration.py \
  tests/embeddings/test_usage_store_integration.py
# 6 passed
```

Treat these results as a baseline. Re-run the relevant commands after any
change; do not assume they remain current.

## Suggested skills for the next agent

- **`implement`** — when the user asks to implement Ticket 12, 13, 15, or the
  embedding-space issue.
  Read its `SKILL.md` completely first; it requires planning, verification, and
  review discipline.
- **`code-review`** — after an implementation, to independently check documented
  standards and the originating ticket/spec.
- **`diagnosing-bugs`** — for an unexpected provider HTTP error, ingestion
  failure, incorrect chunks, or retrieval-quality regression; diagnose before
  changing code.
- **`handoff`** — for a later session transition; save in the user-requested
  workspace `chat/` folder if they again explicitly override the skill's normal
  temporary-directory destination.

## Useful opening prompt for the next chat

> Read `chat/01-handoff.md`, `AGENTS.md`, the relevant ticket, and the spec.
> Do not touch `GuidewireCloudDocs/` or real environment secrets. Check the
> worktree before making edits. I want to continue with Ticket 12.
