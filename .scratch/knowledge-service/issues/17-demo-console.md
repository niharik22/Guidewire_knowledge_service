# 17: Same-origin Demo Console for the existing query API

**Status:** ready-for-human

**Design reference:** `.scratch/knowledge-service/demo-console-spec.md`

**What to build:** A local, query-only Demo Console at `GET /demo`, served by
the existing FastAPI/Docker service. It must be a dependency-free browser
client of `POST /v1/knowledge/query`, not a new retrieval path or a separate
frontend deployment.

**Blocked by:** none

- [x] Serve the console and its static assets from the current FastAPI API
  service at `/demo`; keep all browser API calls same-origin and relative.
- [x] Provide a required question input; required Semantic/Hybrid selector
  (Semantic default); one-option PolicyCenter selector; informational,
  non-editable QUSAR corpus label; and a Generate answer switch (on by
  default). Do not add version/type/max-results controls or sample questions.
- [x] Submit the existing endpoint with `max_results: 8`,
  `include_results: true`, `filters.product: "PolicyCenter"`, the chosen
  search mode, and the chosen `include_answer` value. Never submit QUSAR as
  `filters.version`.
- [x] Present answer, confidence, and warnings separately. Render a safe,
  limited Markdown subset (headings, paragraphs, ordered/unordered lists,
  bold, italics, inline code, and fenced code blocks) using DOM text nodes;
  never interpret model-supplied HTML. Make it explicit when synthesis was
  disabled or failed while retrieval succeeded.
- [x] Provide a collapsed Retrieved evidence section for returned ranked
  anchors, including metadata, score, and full chunk text. State that answer
  citations can validly refer to bounded neighbouring context not included in
  this public result list.
- [x] Provide a collapsible technical view with separately copyable actual
  request body and raw API response body.
- [x] Implement distinct loading, empty-result, 400, 429, network-error, and
  synthesis-warning states; prevent duplicate submits while an operation is
  in flight.
- [x] Keep credentials, provider calls, ingestion, database/admin controls,
  audit events, and browser-side content logging out of the UI.
- [x] Add focused route/static-serving and browser-facing interaction tests;
  retain existing API contract tests as the source of truth for service
  behaviour.

**Out of scope:** Authentication, separate UI service/container, CORS,
dynamic facets, full-Markdown compatibility, persistence of queries,
prewritten sample prompts, and configuration/ingestion/audit UIs.

## Comments

- Scope finalized through the 2026-08-23 `grill-with-docs` session. The
  console is intentionally a local demonstration surface, not a dashboard or
  control plane.
- QUSAR is a presentation-only corpus label in v1. It must not be sent as a
  version filter because the currently indexed records do not have `QUSAR`
  version metadata; doing so would return no results.
- PolicyCenter is deliberately sent as the only product filter for the first
  demo. The planned version-first/global-corpus redesign may replace this
  presentation later; it is not silently anticipated here with a dynamic
  facets API.
- Implemented 2026-08-23 as a dependency-free FastAPI static page at
  `GET /demo`. It calls only the existing relative query endpoint and sends
  the documented fixed request fields. Focused route/static tests,
  browser-client contract tests, and a live browser validation cover the
  initial console, including blank-question validation; the existing query
  API tests continue to own retrieval and synthesis semantics.
- The initial plain-text answer decision was revised after demo feedback:
  answers now render a small, safe Markdown subset. Model-supplied HTML is
  inserted only as text, so answer formatting cannot execute browser markup
  or scripts.
