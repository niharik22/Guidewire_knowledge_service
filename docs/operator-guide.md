# GW Knowledge Service — Operator Guide

This is the day-to-day reference for configuring, running, ingesting, querying,
and safely changing the service. It describes the current implementation.
Planned global-corpus changes are called out explicitly rather than presented
as available commands.

## Quick operating model

```mermaid
flowchart TD
  A[Choose embedding model<br/>provider + dimensions] --> B[Start database and API]
  B --> C[Materialise canonical Markdown]
  C --> D[Embed / reuse existing chunks]
  D --> E[Query semantic or hybrid]
  E --> F{Need prose answer?}
  F -- no --> G[Return ranked evidence]
  F -- yes --> H[LLM synthesis with citations]
```

## Configuration ownership

| Place | Use it for | Never put here |
| --- | --- | --- |
| `~/.zshrc`, Windows user environment, or secret manager | personal API keys and local operator defaults | anything to commit to the repository |
| `.env.example` | names, comments, and safe sample values | a real key |
| Docker Compose environment mapping | variables that must enter the `api` container | secrets hard-coded in the YAML |
| request JSON | question, optional filters, retrieval mode, result/answer choices | budgets, provider keys, model safety limits |

The API reads environment configuration at service startup. After changing an
exported value, recreate the API container so it receives the new environment:

```sh
docker compose up -d --force-recreate api
```

For local CLI commands, load your current shell configuration first:

```sh
source ~/.zshrc
```

On Windows, open a new PowerShell window after setting a persistent Windows
user environment variable. For values needed only once, use
`$env:VARIABLE_NAME = 'value'` in the current PowerShell session.

## Implemented provider matrix

| Role | `*_PROVIDER` value | Adapter status | Required configuration |
| --- | --- | --- | --- |
| Embeddings | `openrouter` | implemented | `OPENROUTER_API_KEY`, `OPENROUTER_EMBEDDING_MODEL`, matching `EMBEDDING_DIMENSIONS` |
| Embeddings | `openai` | implemented | `OPENAI_API_KEY`, `OPENAI_EMBEDDING_MODEL`, matching `EMBEDDING_DIMENSIONS` |
| Embeddings | `fake` | implemented test double | `EMBEDDING_DIMENSIONS`; not semantic production retrieval |
| Answer synthesis | `openrouter` | implemented | `OPENROUTER_API_KEY`, `OPENROUTER_LLM_MODEL` |
| Answer synthesis | `openai` | implemented | `OPENAI_API_KEY`, `OPENAI_LLM_MODEL` |
| Answer synthesis | `anthropic` | implemented (Claude) | `ANTHROPIC_API_KEY`, `ANTHROPIC_LLM_MODEL` |
| Answer synthesis | `azure` | implemented (Azure OpenAI) | `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION` |
| Answer synthesis | `fake` | implemented test double | no credential; deterministic test answer only |

There is no Anthropic/Claude or Azure embedding adapter in the current code.
They can synthesize an answer over evidence retrieved by a supported embedding
provider, such as OpenRouter or OpenAI.

## Essential variables

### Data locations

| Variable | Meaning | Docker Compose use |
| --- | --- | --- |
| `DOCUMENTS_ROOT` | application path containing product folders | `/documents` inside the container |
| `CANONICAL_DOCUMENTS_ROOT` | application path for generated Markdown | `/canonical-documents` inside the container |
| `KNOWLEDGE_DOCUMENTS_DIR` | host path bind-mounted to `/documents` read-only | set before `docker compose up` |
| `KNOWLEDGE_CANONICAL_DOCUMENTS_DIR` | host path bind-mounted to `/canonical-documents` | set before `docker compose up` |
| `OCR_TEXT_THRESHOLD` | a PDF page with fewer extracted text characters than this is OCR'd | default `40` |
| `DOCUMENT_TYPE_MAPPING` | optional JSON object mapping current top-level categories to document types | only change for a different current corpus layout |

The raw source mount is intentionally read-only. Do not point it at a folder
that the service should be allowed to mutate; it should remain the source of
truth.

### Embedding configuration

| Variable | Purpose | Change impact |
| --- | --- | --- |
| `EMBEDDING_PROVIDER` | `fake`, `openrouter`, or `openai` | provider change creates another embedding space |
| `EMBEDDING_DIMENSIONS` | output-vector length | must exactly match the model; affects table identity |
| `OPENROUTER_EMBEDDING_MODEL` | OpenRouter embedding model slug | new model requires new embedding corpus |
| `OPENAI_EMBEDDING_MODEL` | OpenAI embedding model name | new model requires new embedding corpus |
| `OPENROUTER_API_KEY` | OpenRouter credential | secret; used by both OpenRouter adapters |
| `OPENAI_API_KEY` | OpenAI credential | secret |
| `QUERY_MAX_INPUT_BYTES` | optional stricter UTF-8 byte limit for a query | does not change stored data |

For the current OpenRouter LFM embedding model:

```sh
export EMBEDDING_PROVIDER=openrouter
export OPENROUTER_EMBEDDING_MODEL='liquid/lfm-2.5-embedding-350m:free'
export EMBEDDING_DIMENSIONS=1024
export OPENROUTER_API_KEY='your-secret-key'
```

The adapter has a conservative hard query input ceiling of 400 UTF-8 bytes for
this specific LFM model. `QUERY_MAX_INPUT_BYTES` can tighten it, but cannot
increase it. For a different OpenRouter embedding model, the adapter has no
inherited LFM ceiling; set `QUERY_MAX_INPUT_BYTES` to that model's documented
safe input size until the adapter knows it natively.

### Answer-synthesis configuration

| Variable | Purpose | Default / note |
| --- | --- | --- |
| `LLM_PROVIDER` | `fake`, `openrouter`, `openai`, `anthropic`, or `azure` | `fake` is deterministic testing only |
| `OPENROUTER_LLM_MODEL` | OpenRouter chat model slug | must be currently available to the account |
| `OPENAI_LLM_MODEL` | OpenAI chat model name | local-code option |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_LLM_MODEL` | Anthropic configuration | local-code option |
| `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION` | Azure OpenAI configuration | all required for Azure |
| `SYNTHESIS_ENABLED` | deployment-wide kill switch for all LLM answer calls | `true` by default |
| `SYNTHESIS_MAX_OUTPUT_TOKENS` | maximum output tokens sent as `max_tokens` to the LLM | always-on safety ceiling, default `4096` |
| `SYNTHESIS_TIMEOUT_SECONDS` | application deadline for one answer call | always-on, default `60` seconds |

`SYNTHESIS_MAX_OUTPUT_TOKENS` is a provider request parameter, not text added
to the prompt. It caps the length the provider may generate; it is not a target
answer length. Keep it generous enough for an LLM consumer that needs technical
detail, while preventing unexpectedly large output.

The current Docker Compose file explicitly passes the OpenRouter values used by
the running deployment. The code has additional OpenAI/Anthropic/Azure
adapters, but Compose does **not** currently forward their credentials/model
settings to the `api` container. Local `uv` commands can use the variables
directly; Docker needs a local, uncommitted Compose override before it can use
those adapters.

For example, create a machine-local `compose.providers.yaml` (do not commit
secrets) and start with both Compose files:

```yaml
# compose.providers.yaml
services:
  api:
    environment:
      OPENAI_API_KEY: ${OPENAI_API_KEY:-}
      OPENAI_EMBEDDING_MODEL: ${OPENAI_EMBEDDING_MODEL:-text-embedding-3-small}
      OPENAI_LLM_MODEL: ${OPENAI_LLM_MODEL:-gpt-4o-mini}
      ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY:-}
      ANTHROPIC_LLM_MODEL: ${ANTHROPIC_LLM_MODEL:-claude-3-5-haiku-20241022}
      AZURE_OPENAI_API_KEY: ${AZURE_OPENAI_API_KEY:-}
      AZURE_OPENAI_ENDPOINT: ${AZURE_OPENAI_ENDPOINT:-}
      AZURE_OPENAI_DEPLOYMENT: ${AZURE_OPENAI_DEPLOYMENT:-}
      AZURE_OPENAI_API_VERSION: ${AZURE_OPENAI_API_VERSION:-2024-10-21}
```

Run it from macOS zsh or Windows PowerShell with the provider variables set in
that shell/user environment:

```sh
docker compose -f docker-compose.yml -f compose.providers.yaml up -d --build
```

The command syntax is the same in PowerShell. Do not add the actual key to the
YAML file; Compose substitutes it from the environment.

## Model changes: what to change and what to re-ingest

| Change | Change variables | Re-ingest? | Why |
| --- | --- | --- | --- |
| Switch LLM/chat model | `LLM_PROVIDER`, LLM model variable, its key | No | only answer prose changes |
| Change embedding model with same dimensions | embedding provider/model | Yes, into a new space | vectors from different models are not comparable |
| Change embedding dimensions | provider/model and `EMBEDDING_DIMENSIONS` | Yes, into a new space | pgvector column has a fixed vector length |
| Change raw PDF/Markdown | none, unless provider changes | Only changed document chunks | idempotent ingestion reuses unchanged chunks |
| Change canonical extraction/OCR policy | e.g. `OCR_TEXT_THRESHOLD` | Materialise, then ingest changed artifacts | text/chunks may change |

An embedding space is identified by **provider + model + dimensions**. The
application derives a distinct table name from those values. It does not delete
the prior table when you change model; this prevents accidental mixing, but you
must ingest the corpus before querying the new space.

Do not use the fake embedding provider to stand in for production retrieval.
It is a deterministic test double, not semantic knowledge.

## Ingestion commands

Run the following outside Docker when using the local `uv` environment, after
starting the database and exporting a valid `DATABASE_URL` if it is not the
default local URL.

### Generate Markdown only — no provider spend

```sh
uv run python -m knowledge_service.ingestion.cli \
  GuidewireCloudDocs/PolicyCenter \
  --materialize-only
```

This is the safest first command for a new corpus. It extracts text and uses
OCR for sparse pages, writing only the canonical Markdown location.

### Re-embed existing canonical Markdown

```sh
uv run python -m knowledge_service.ingestion.cli \
  GuidewireCloudDocs/PolicyCenter \
  --reuse-existing-artifacts
```

This skips raw PDF parsing and works from persisted Markdown. It can still make
embedding calls for new/changed chunks, so inspect provider limits and audit
logs before running it against a large corpus.

### Complete current pipeline

```sh
uv run python -m knowledge_service.ingestion.cli GuidewireCloudDocs/PolicyCenter
```

This first makes all canonical artifacts and then writes/reuses chunks and
vectors. It is idempotent for matching chunks: unchanged chunks preserve their
existing stored embedding.

### HTTP-triggered current pipeline

With the API running, the following accepts an asynchronous product-root job:

```sh
curl -i http://localhost:8000/v1/knowledge/documents \
  -H 'content-type: application/json' \
  -d '{"product":"PolicyCenter"}'
```

It returns `202 Accepted` quickly. Follow background progress with:

```sh
docker compose logs -f api
```

The current command and HTTP endpoint are product-root based. The planned
version-first global corpus is not implemented yet; do not use the current
endpoint to ingest the new deduplicated 63-PDF release bucket until the new
spec/tickets are implemented.

## Query API

The curl examples below use Unix/macOS syntax. In Windows PowerShell, use
`curl.exe` with PowerShell backticks for line continuations, or use
`Invoke-RestMethod` as shown after the examples. Do not rely on the `curl`
alias, which can map to PowerShell's different `Invoke-WebRequest` command.

Minimal retrieval request:

```sh
curl -s http://localhost:8000/v1/knowledge/query \
  -H 'content-type: application/json' \
  -d '{"question":"What does genExternalSchemas do?"}'
```

Windows PowerShell equivalent:

```powershell
$body = @{
  question = 'What does genExternalSchemas do?'
  search_mode = 'hybrid'
  include_answer = $true
  include_results = $false
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://localhost:8000/v1/knowledge/query' -ContentType 'application/json' -Body $body
```

Useful request fields:

| Field | Required? | Meaning |
| --- | --- | --- |
| `question` | Yes | natural-language query |
| `filters` | No | optional object; current fields are `product`, `document_type`, `version` |
| `search_mode` | No | `semantic` (default) or `hybrid` |
| `max_results` | No | number of ranked anchors to return; default `8` |
| `include_answer` | No | request synthesis if deployment-level switch permits it; default `true` |
| `include_results` | No | include raw ranked chunks; default `true` |

Examples:

```sh
# Lean answer for another LLM
curl -s http://localhost:8000/v1/knowledge/query \
  -H 'content-type: application/json' \
  -d '{
    "question":"How are externalized JSON schemas configured?",
    "search_mode":"hybrid",
    "include_answer":true,
    "include_results":false
  }'

# Current strict metadata scope when the caller knows it
curl -s http://localhost:8000/v1/knowledge/query \
  -H 'content-type: application/json' \
  -d '{
    "question":"How are contacts maintained?",
    "filters":{"product":"PolicyCenter","version":"2026.07.0"},
    "include_answer":false
  }'
```

No filter object is required. An omitted filter does not limit retrieval. The
future version-first corpus design is expected to remove product from the
normal public filter surface and make release/version the primary scope.

## Limits, audits, and cost controls

### Embedding controls

| Variable | Scope | Default |
| --- | --- | --- |
| `EMBEDDING_LIMITS_ENABLED` | enables/disables service-owned token, call, and configured cost ceilings | `true` |
| `EMBEDDING_QUERY_MAX_INPUT_TOKENS` | estimated token budget for one query operation | `4096` |
| `EMBEDDING_QUERY_MAX_CALLS` | provider calls allowed for one query operation | `1` |
| `EMBEDDING_INGESTION_MAX_INPUT_TOKENS` | estimated token budget for one ingestion operation | `100000000` |
| `EMBEDDING_INGESTION_MAX_CALLS` | provider calls allowed for one ingestion operation | `100000` |
| `EMBEDDING_RATE_CARD_VERSION` | label for your pricing source | unset |
| `EMBEDDING_INPUT_COST_PER_MILLION_TOKENS_USD` | rate-card input price | unset |
| `EMBEDDING_QUERY_MAX_ESTIMATED_COST_USD` | optional per-query cost preflight ceiling | unset |
| `EMBEDDING_INGESTION_MAX_ESTIMATED_COST_USD` | optional per-ingestion cost preflight ceiling | unset |

Set `EMBEDDING_LIMITS_ENABLED=false` to keep audit logs while bypassing the
service-owned token/call/cost ceilings. This does **not** bypass an embedding
model's hard input maximum, nor does it remove provider rate limits.

### Generation controls

| Variable | Scope | Default |
| --- | --- | --- |
| `GENERATION_LIMITS_ENABLED` | enables configured synthesis cost preflight | `false` |
| `GENERATION_RATE_CARD_VERSION` | label for generation pricing source | unset |
| `GENERATION_INPUT_COST_PER_MILLION_TOKENS_USD` | rate-card prompt price | unset |
| `GENERATION_OUTPUT_COST_PER_MILLION_TOKENS_USD` | rate-card completion price | unset |
| `GENERATION_MAX_ESTIMATED_COST_USD` | optional per-synthesis-call ceiling | unset |

`SYNTHESIS_MAX_OUTPUT_TOKENS` and `SYNTHESIS_TIMEOUT_SECONDS` remain active
even when `GENERATION_LIMITS_ENABLED=false`. The switch controls only a
configured monetary preflight; it does not make generation unbounded.

Cost ceilings require a complete rate card. The service rejects partial rate
card configuration at startup rather than silently calculating with incomplete
pricing. A rate card is operator-maintained. It is not automatically fetched
from an embedding or LLM call.

### Reading audit logs correctly

Embedding events use `embedding_usage_recorded`; generation events use
`generation_usage_recorded`. They deliberately have different shapes:

- Embedding: `input_count`, estimated/provider input tokens, optional billed
  cost, operation (`query` or `ingestion`), outcome.
- Generation: estimated prompt tokens, provider-reported prompt and completion
  tokens when available, duration, optional billed cost, outcome.

`estimated_*` values are local estimates. `prompt_tokens`,
`completion_tokens`, `input_tokens`, and `billed_cost_usd` are only as
authoritative as the provider response; they can be `null`. Usage events omit
the secret, question text, prompt text, answer text, and vectors.

## Backup and migration operations

For a portable backup, use PostgreSQL logical dump/restore rather than copying
a Docker volume. See [Workstation Setup](setup-workstation.md#6-restore-an-existing-database-optional-recommended-for-a-second-laptop)
for exact commands.

Before a model change, archive the database first. Then change the embedding
identity, materialise/reuse canonical artifacts as appropriate, and ingest the
whole intended corpus into the new embedding space. Keep the old database or
table until retrieval evaluation says the new one is ready.

## Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| `401 User not found` | API key is missing/invalid in the API container | export the correct key, recreate `api`, verify only the provider/model names inside container |
| `404` from chat completions | requested OpenRouter chat model/slug is unavailable | choose a currently available model; no re-ingestion is needed |
| `429` from embeddings | provider rate limit, or an enabled service budget | inspect `embedding_usage_recorded`; retry after provider limit or adjust explicit server controls deliberately |
| `400 Question exceeds ... bytes` | question is above the active embedding model input ceiling | shorten question or configure a model with a suitable documented limit; do not loosen above adapter hard limit |
| answer is `null` + `Answer synthesis failed.` | provider failure, timeout, or citation validation rejection | retrieval results remain valid; inspect API logs and model availability |
| empty results / no matching filters warning | filter scope contains no matching chunks | omit or correct the filters, or confirm the corpus/index was ingested |
| no new Markdown after `--materialize-only` | wrong source/canonical root, no supported documents, or artifact reuse | check paths and `canonicalization_completed` logs |
| unexpected re-embedding | canonical text or chunk identity changed, or switched embedding space | inspect ingestion summary and preserve canonical artifacts; model switches require re-ingestion |

## Operator safety checklist

- Do not commit `.env`, keys, corpus PDFs, canonical artifacts, backups, or
  Docker database volumes.
- Validate a new OpenRouter model with a small retrieval/synthesis request
  before a large ingestion.
- Materialise Markdown first for a new corpus, then inspect it if quality
  matters before paying for embeddings.
- Back up PostgreSQL before destructive restore operations or embedding-model
  migrations.
- Treat an LLM answer as grounded only when it has valid citations and no
  synthesis warning.
- Keep the planned global version-first corpus separate from the current
  product-scoped index until its dedicated redesign is implemented.
