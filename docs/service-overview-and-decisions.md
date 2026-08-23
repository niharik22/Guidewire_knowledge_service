# GW Knowledge Service — Architecture and Decisions

## Purpose

GW Knowledge Service turns a large body of Guidewire documentation into a
local, evidence-grounded HTTP service. A caller asks a natural-language
question; the service retrieves relevant documentation and can optionally ask
an LLM to compose a cited answer from that evidence.

It is not an autonomous agent, does not browse the web, and does not let an
LLM search the database. Retrieval and answer writing are deliberately
separate responsibilities.

## The system in one picture

```mermaid
flowchart LR
  R[Raw PDFs and Markdown<br/>host filesystem] --> X[Extract text<br/>OCR sparse PDF pages]
  X --> M[Canonical Markdown<br/>host filesystem]
  M --> C[Chunk + metadata]
  C --> E[Embedding adapter]
  E --> V[(PostgreSQL + pgvector<br/>vector + lexical index)]

  Q[HTTP question] --> QE[Embed question]
  QE --> S[Semantic retrieval]
  Q --> L[Lexical retrieval<br/>when hybrid]
  S --> F[Rank / fuse candidates]
  L --> F
  F --> W[Ranked result chunks]
  W --> N[Bounded neighbour context]
  N --> A[Optional LLM synthesis]
  A --> O[Cited answer]
```

## What is persisted, and why

| Asset | Location | Why it exists | Can it be recreated? |
| --- | --- | --- | --- |
| Raw documentation | host document directory | Authoritative source material | No — retain it safely |
| Canonical Markdown | host canonical directory | Human-readable, reusable extraction/OCR artifact | Yes, from raw docs |
| Chunks, metadata, embeddings, lexical index | PostgreSQL/pgvector | Fast semantic and lexical retrieval | Yes, from canonical Markdown plus an embedding model |
| Usage audit records | PostgreSQL plus structured logs | Operational visibility and budget evidence | Not without a database backup |
| API keys | shell environment / secret manager | Provider authentication | No — never store in Git |

The container image intentionally contains application code, not large PDFs,
canonical artifacts, or the database. Docker Compose mounts the two document
directories from the host. This keeps an image small and lets a user add or
replace their private corpus without rebuilding an image.

## Ingestion flow

```mermaid
flowchart TD
  A[Choose corpus root] --> B[Recursive discovery]
  B --> C[Materialise every document]
  C --> D{Text layer sufficient?}
  D -- Yes --> E[Extract PDF text / copy Markdown]
  D -- No --> F[OCR affected sparse pages]
  E --> G[Canonical Markdown artifact]
  F --> G
  G --> H[Parse sections and pages]
  H --> I[Chunk to adapter-safe size]
  I --> J{Existing matching chunk?}
  J -- Yes --> K[Reuse stored embedding]
  J -- No --> L[Call embedding provider]
  K --> M[Upsert vectors and lexical text]
  L --> M
```

### Decisions behind the flow

1. **Raw documents are immutable.** The service reads raw PDFs from a
   read-only mount and writes generated material only to the canonical
   directory. This protects the original corpus.
2. **Canonical Markdown comes before embedding.** Text extraction and OCR are
   expensive and model-independent. Persisting Markdown makes the content
   inspectable and lets operators re-embed without repeatedly processing PDFs.
3. **Embeddings are model-specific.** A vector is meaningful only in the
   embedding space created by the same provider/model/dimension combination.
   The application derives a separate table name for each such identity.
4. **Re-ingestion is idempotent.** Existing matching chunks reuse their stored
   vector. A normal run does not pay to re-embed unchanged content.
5. **Batching and limits protect providers.** The OpenRouter embedding adapter
   batches no more than 128 inputs per request, retries rate limits with
   backoff, and the audit wrapper records every dispatch outcome.

## Query and answer flow

```mermaid
sequenceDiagram
  participant Caller
  participant API
  participant Embed as Embedding adapter
  participant DB as pgvector/Postgres
  participant LLM as LLM adapter

  Caller->>API: question + optional filters + mode
  API->>API: validate question input size
  API->>Embed: embed question
  Embed-->>API: query vector
  API->>DB: semantic search
  opt hybrid mode
    API->>DB: lexical full-text search
    API->>API: reciprocal-rank fusion
  end
  DB-->>API: ranked anchors
  API->>DB: bounded neighbouring chunks
  opt include_answer and synthesis enabled
    API->>LLM: question + evidence only
    LLM-->>API: proposed cited answer
    API->>API: validate cited chunk IDs
  end
  API-->>Caller: answer, confidence, warnings, optional results
```

### Retrieval choices

- **Semantic mode** embeds the question and finds text with similar meaning.
  It is the default.
- **Hybrid mode** combines semantic candidates with PostgreSQL lexical
  full-text candidates using reciprocal-rank fusion. This improves retrieval
  for exact terms, class names, file extensions, API paths, and identifiers.
- **Neighbouring chunks** are used internally for answer synthesis so the LLM
  sees enough local context to make a complete statement. They are not
  returned as extra public `results`; callers receive the ranked anchors and,
  when requested, the resulting cited answer.

The caller can request `include_results: false` for a lean response intended
for another LLM. This does not reduce the evidence used internally for a
grounded answer.

### Evidence and trust boundaries

The documentation-synthesizer receives only retrieval-selected evidence.
It cannot query PostgreSQL or use tools. A substantive generated answer must
contain `[chunk_id]` markers, and the service validates every marker against
the evidence context before returning it. If the provider fails, times out, or
returns invalid citations, retrieval still succeeds; the response has
`answer: null` and a warning rather than an invented answer.

This makes answers **traceable**, not automatically perfect. Good operational
practice is to retain citations, test representative technical questions, and
use the confidence/warnings signal before treating an answer as authoritative.

## Current metadata model

The current implementation derives `product` from the top-level corpus folder
and uses `document_type`, `version`, title, section, page, source path,
checksum, extraction method, and source order as chunk metadata. Query filters
for product, document type, and version are optional: an omitted filter does
not restrict search.

This was the right initial model for a product-folder corpus, but it creates a
problem for Guidewire downloads that duplicate the same logical guide under
several product/category paths.

## Planned direction: version-first global corpus

The next corpus redesign is a **planned decision, not current behaviour**.
The intended operating model is:

```mermaid
flowchart LR
  A[Downloaded files<br/>multiple products/categories] --> B[Filename-normalised<br/>dedup catalog]
  B --> C[One global release bucket<br/>e.g. 2026.07]
  C --> D[One canonical artifact<br/>per logical document]
  D --> E[One chunk/vector set<br/>per embedding space]
  Q[Query] --> F[Global semantic / hybrid retrieval]
  F --> G[Optional version filter]
```

The agreed business rule is that an identical normalized filename represents
the same logical Guidewire document regardless of its download folder or
product label. The new design should:

- treat filename (including normalisation of downloader copies such as
  `ReleaseNotes (1).pdf`) as logical-document identity;
- preserve alternate paths/checksums as audit metadata, not duplicate search
  content;
- ingest a single global release bucket (the current manual bucket is about
  63 unique PDFs);
- make the release/version explicit and remove product as the normal public
  query filter;
- create a fresh canonical/vector corpus rather than mixing this data with the
  existing product-scoped index;
- retain the existing index until the global corpus is verified.

This work needs a dedicated spec and tickets before implementation. Existing
product-scoped tickets describe the baseline and should be marked superseded
where appropriate rather than silently rewritten.

## Provider and model seams

The service depends on two provider-neutral protocols. The supported adapters
are intentionally not identical because an embedding provider must expose an
embedding endpoint, while answer synthesis needs a chat-completions endpoint:

| Concern | Interface | Implemented real adapters | Test option |
| --- | --- | --- | --- |
| Text → vector | `EmbeddingClient` | OpenRouter, OpenAI | deterministic fake embedding client |
| Evidence → prose answer | `LLMClient` | OpenRouter, OpenAI, Anthropic (Claude), Azure OpenAI | deterministic fake LLM client |

Anthropic/Claude and Azure OpenAI are therefore already implemented as
**answer-synthesis adapters**. They are not current embedding-provider
adapters. The provider-neutral interfaces keep this distinction contained: the
retrieval path only depends on `EmbeddingClient`; the answer path only depends
on `LLMClient`.

Changing the **LLM model** affects only answer writing; existing vectors stay
valid. Changing the **embedding model, provider, or dimensions** creates a
different embedding space, so the service uses a different pgvector table and
the corpus must be embedded into that new space before it can be queried.

## Cost, limits, and observability

Every embedding call and synthesis call emits structured metadata-only audit
information. Logged fields include operation, provider/model, input counts,
provider-reported token data when supplied, rate-card estimates when the
operator has configured them, outcome, duration (for generation), and a
correlation ID. The service does not log API keys, full prompts, full answers,
or vectors in those usage audit records.

There are two separate control families:

| Family | What it protects | Always active | Optional enforcement switch |
| --- | --- | --- | --- |
| Embedding | query/ingestion calls, estimated input tokens/cost | audit logging; adapter input limits | `EMBEDDING_LIMITS_ENABLED` |
| Generation | synthesis call estimated cost | audit logging; output-token ceiling; timeout | `GENERATION_LIMITS_ENABLED` |

An estimate is locally calculated from an operator-maintained rate card. A
provider-reported token count or billed cost, when present, is provider data;
otherwise those fields are `null`. Do not treat a `0` billed cost from a free
model as a durable pricing guarantee.

## Scope boundary

This service is a retrieval-and-synthesis layer. It does not replace source
control, Guidewire documentation governance, a secret manager, or an LLM
evaluation programme. Its durable value is the reproducible path from source
document to cited evidence and a controlled way to expose that evidence to
other applications.
