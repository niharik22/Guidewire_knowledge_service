# 16: Generation (LLM synthesis) usage audit and optional cost ceiling

**What to build:** A metadata-only, structured-log audit trail for
`documentation-synthesizer` / `LLMClient` calls, plus an optional,
server-owned pre-dispatch generation cost ceiling. It is parallel in spirit to
ticket 14's embedding-usage audit but has its own generation-shaped event
(prompt/completion tokens, one call per query). Ticket 16 deliberately does
**not** add a Postgres table, audit API, or durable in-service history.

**Blocked by:** 12 (synthesis agent + `include_answer` toggle)

**Status:** ready-for-human

- [x] Every dispatched `LLMClient.generate()` call, including deterministic
  fake-client calls used in tests, emits one `generation_usage_recorded`
  structured-log event. The event is correlated to the request and has
  `operation="synthesis"`; there is no Postgres generation-usage table.
- [x] The generation-shaped event contains: event ID, timestamp, correlation
  ID, provider, model, `model_source` (`provider_reported` or `configured`),
  duration in milliseconds, prompt and completion token counts when reported,
  `estimated_cost_usd`, `maximum_possible_cost_usd`, `billed_cost_usd`, rate
  card version, whether budget enforcement was enabled, and the outcome.
- [x] Provider-reported token counts take precedence. A complete configured
  input/output rate card may calculate `estimated_cost_usd` only when actual
  token counts are available. If usage is absent, that field is `null` and the
  conservative pre-dispatch amount is recorded separately as
  `maximum_possible_cost_usd`; estimates are never labelled billed cost.
- [x] Audit events never contain the question, prompt, evidence/chunk text,
  answer, API key, or vectors. Existing Ticket 12 synthesis trace logs retain
  their separately-required evidence chunk IDs; Ticket 16 must not add them
  to its new usage event.
- [x] Outcomes distinguish `completed`, `provider_failed`, `timed_out`,
  `cancelled`, and `limit_exceeded`. Citation-validation rejection remains a
  completed provider call for usage purposes and is recorded by the existing
  synthesis-validation log.
- [x] An audit/logging failure never fails an otherwise valid knowledge query.
  Provider errors, timeouts, and cancellation keep Ticket 12's existing safe
  answer-failure behavior. Ticket 16 adds no synthesis retry behavior.
- [x] Add these server-only settings to `Settings`, `.env.example`, and Docker
  Compose, without reading or changing a real `.env` file:

  ```text
  GENERATION_LIMITS_ENABLED=false
  GENERATION_RATE_CARD_VERSION=
  GENERATION_INPUT_COST_PER_MILLION_TOKENS_USD=
  GENERATION_OUTPUT_COST_PER_MILLION_TOKENS_USD=
  GENERATION_MAX_ESTIMATED_COST_USD=
  ```

- [x] `SYNTHESIS_MAX_OUTPUT_TOKENS` and `SYNTHESIS_TIMEOUT_SECONDS` remain
  always-on, configurable safety controls, independent of
  `GENERATION_LIMITS_ENABLED`. Ticket 15 owns user-visible input-size limits.
- [x] When `GENERATION_LIMITS_ENABLED=false`, the service audits calls but
  bypasses the optional cost ceiling. When enabled, an unset
  `GENERATION_MAX_ESTIMATED_COST_USD` still permits synthesis; when it is set,
  a complete, versioned input/output rate card is required at startup.
- [x] Before a cost-limited provider call, conservatively estimate prompt
  tokens plus `SYNTHESIS_MAX_OUTPUT_TOKENS`. If that maximum would exceed the
  configured ceiling, do not call the provider; emit a `limit_exceeded` event
  and return HTTP 200 with retrieval results intact, `answer: null`, and a
  clear generation-limit warning.

**Out of scope:** Postgres persistence or a public reporting API for
generation usage; a provider pricing lookup; an input-length limit (Ticket
15); generation retries; and a per-period/cumulative budget.

## Comments

- Scope finalized through the 2026-08-23 `grill-with-docs` session. The
  operator chose structured logs only for now; external log collection and
  retention are deployment responsibilities. A later ticket can add durable
  reporting if needed.
- The cost ceiling is intentionally per synthesis call, not a cumulative
  period budget. It uses a conservative pre-dispatch maximum so it can block
  before provider cost is incurred. Output and timeout safety controls remain
  active even in audit-only mode.
- 2026-08-23: Implemented with provider-neutral `GenerationUsage` metadata and
  a structured-log-only `GenerationUsageAuditor`. The wrapper owns the
  configured synthesis timeout so timeout, failure, cancellation, completion,
  and pre-dispatch cost-limit outcomes are audited exactly once; no retry or
  Postgres persistence was added. Verified with focused audit/API tests, the
  full test suite, and strict type checking.
- Rate-card values are validated atomically whenever any is supplied, including
  audit-only mode. This is deliberately stricter than merely deferring a
  malformed partial configuration until an operator later enables the ceiling.
