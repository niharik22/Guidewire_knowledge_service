Status: ready-for-agent

# Demo Console

## Problem statement

The Knowledge Service already provides a reusable HTTP query API, but its
current ways of demonstrating retrieval and synthesis are shell commands and
raw JSON. That is appropriate for an external LLM or service integration, but
not for a human demonstration on a work laptop. We need a small, local,
read-only interface that makes the existing service behaviour visible without
creating a second retrieval path, exposing credentials, or turning the
service into an administrative dashboard.

## Solution

Add a dependency-free **Demo Console** served by the existing FastAPI service
at `GET /demo`. The browser calls the existing, same-origin
`POST /v1/knowledge/query` endpoint; it does not call Postgres, OpenRouter,
or an LLM provider directly. The console is query-only and bundled into the
current API Docker image, so `docker compose up -d` remains the only startup
step.

The initial console is deliberately tailored to the current PolicyCenter demo
corpus while retaining the API's real request/response contract. It shows a
fixed PolicyCenter product filter and an informational QUSAR label. The QUSAR
label is not a `version` filter and must not be sent to the API: the currently
indexed data does not use `QUSAR` as its version metadata value.

## User stories

1. As a demo presenter, I want to open `/demo` after starting Docker Compose,
   so that I can demonstrate the existing service without shell commands.
2. As a presenter, I want a required free-text question field and a required
   Semantic/Hybrid search-mode selection, so that I can demonstrate either
   retrieval mode with arbitrary questions.
3. As a presenter, I want Semantic selected initially and the service's
   standard `max_results: 8` used without a UI control, so that the default
   demonstration is simple and predictable.
4. As a presenter, I want the API request to apply `product: "PolicyCenter"`
   through the current API filter, so that the initial demo is clearly scoped
   to the currently available corpus.
5. As a presenter, I want to see `QUSAR` as an informational corpus label,
   while the UI omits `filters.version` from the actual request, so that the
   demo conveys its intended corpus context without returning an empty result
   set from a non-matching version filter.
6. As a presenter, I want **Generate answer** enabled by default and
   switchable off per request, so that I can demonstrate both answer synthesis
   and retrieval-only output.
7. As a human viewer, I want the synthesized answer displayed in a prominent
   right-side card with common Markdown formatting, so that lists, emphasis,
   and code are readable without allowing model-supplied HTML to run.
8. As a human viewer, I want an expandable Retrieved evidence section with
   ranked result metadata and chunk text, so that I can inspect the documents
   behind an answer when useful without overwhelming the main result.
9. As a human viewer, I want confidence and warnings shown distinctly from the
   answer, so that a retrieval-derived confidence level and any degraded
   behaviour are not mistaken for an LLM self-assessment.
10. As a technical viewer, I want a collapsible panel containing copyable
    request and raw response JSON, so that another LLM or HTTP client can use
    the exact same API contract.
11. As a presenter, I want visible loading, success, empty-result, 400,
    429, network-error, and synthesis-warning states, so that a demo neither
    hides failure nor presents a failed synthesis as a successful answer.

## Implementation decisions

- **One service, same origin:** serve static HTML, CSS, and JavaScript from
  the existing FastAPI application at `/demo`. Browser requests use the
  relative `/v1/knowledge/query` URL. Do not add a frontend build tool,
  separate container, proxy, CORS policy, or database/frontend credential.
- **Query contract:** the console is a thin client of the existing endpoint.
  Every submission includes a non-empty `question`, `search_mode`,
  `max_results: 8`, `include_answer`, `include_results: true`, and
  `filters: {"product": "PolicyCenter"}`. It does not send `version` or
  `document_type`.
- **Controls:** show a one-option PolicyCenter selector to make the current
  scope explicit; it is not a dynamic corpus facet. Display a non-editable
  `QUSAR` corpus label beside it, labelled informational/not applied as a
  search filter. No product/version/type free-text filters, no max-results
  control, and no prewritten sample questions are included in v1.
- **Search/answer defaults:** Semantic is the initial required selection.
  Hybrid is selectable. Generate answer is initially on; when switched off,
  the console submits `include_answer: false`, continues retrieval, and says
  that answer synthesis was disabled for that request.
- **Answer and evidence:** render a deliberately small Markdown subset:
  headings, paragraphs, ordered/unordered lists, bold, italics, inline code,
  and fenced code blocks. Build it with DOM text nodes, never `innerHTML`, so
  raw model-supplied HTML remains visible text. Keep retrieved anchor results
  collapsed initially. Label them **Retrieved evidence**, not “all cited
  sources”: a valid synthesis can cite bounded neighbouring context that is
  intentionally not in the public ranked `results` array. Explain this in a
  concise note near citations/evidence.
- **API panel:** show the actual body sent and the raw endpoint response
  separately, with copy affordances. This panel is secondary to the
  human-friendly answer/evidence view.
- **Safety/observability:** never surface API keys, provider prompts, audit
  events, provider usage data, database controls, or ingestion controls in
  the console. Do not add browser-side logging of question/answer contents.
- **Layout:** use a polished, restrained internal-tool layout. On a desktop,
  place query/evidence on the left and the answer card on the right. On a
  narrow screen, stack them vertically.

## Acceptance criteria

- `GET /demo` loads from the running API container without a second service
  or a cross-origin request.
- A blank question cannot be submitted from the UI; the controls are disabled
  while a request is in flight.
- The default submit sends Semantic mode, `max_results: 8`,
  `include_answer: true`, `include_results: true`, and a PolicyCenter-only
  filter. The visible QUSAR label is absent from the request body.
- Changing Semantic/Hybrid or Generate answer changes only the corresponding
  existing API fields; the console does not implement a new backend query
  path.
- The answer card renders the documented safe Markdown subset while preserving
  all other model text literally; raw HTML never becomes browser markup. A
  null answer paired with a synthesis warning remains visibly a
  partial/retrieval result, not a successful empty answer.
- Returned confidence and warnings are visible. Returned ranked results are
  inspectable in a collapsed evidence panel, including document metadata,
  score, and chunk text.
- A `400`, `429`, network error, empty results, and an HTTP 200 response with
  synthesis warnings each have clear, distinct UI treatment.
- Request and raw response JSON can be copied and match the request/response
  shown in the interface.
- Focused backend/static-serving and browser-facing interaction tests cover
  the route, the request body defaults/changes, successful answer and
  retrieval-only states, and the specified error/warning states. Existing API
  contract tests remain the source of truth for retrieval semantics.

## Out of scope

- Authentication, public hosting, multi-user access, or authorization.
- Ingestion triggers, job-status views, database backup/restore, provider
  configuration, audit-log views, cost reporting, or any other operator/admin
  capability.
- A new API, an API contract change, browser access to provider/database
  credentials, or a browser-to-provider call.
- Dynamic metadata facets, corpus discovery, or support for the planned
  version-first/global corpus model. Those are follow-up work and must replace
  the v1 PolicyCenter/QUSAR presentation deliberately rather than silently.
- Full-Markdown compatibility, saved history, analytics, share links,
  prewritten/sample questions, or a full frontend framework.

## Further notes

- The UI is a human demonstration client. An external LLM should normally
  call the HTTP API directly; the copyable JSON panel makes that contract
  demonstrable without making the UI an integration layer.
- `include_results: true` is intentional for the human demo even when the
  answer is the main visual output. API callers remain free to choose a lean
  response with `include_results: false`.
