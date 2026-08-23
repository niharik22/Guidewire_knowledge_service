# 12: Synthesis agent + include_answer toggle

**What to build:** The `documentation-synthesizer` agent, built as a first-class part of this service rather than deferred. When `include_answer: true` (the default) on `POST /v1/knowledge/query`, the already-retrieved top-K results are handed to the agent and `answer` is populated with a composed, cited prose response. When `false`, `answer` stays `null` and no LLM call happens.

**Blocked by:** 06 (metadata filters on query), 08 (neighbouring-chunk context expansion)

**Status:** needs-triage

- [x] When `include_answer: true` (default) on `POST /v1/knowledge/query`, and `SYNTHESIS_ENABLED` is true, and retrieval returned at least one match, the retrieval service's top-K ranked anchors plus their bounded neighbouring context (ticket 8's `EvidenceContext`) are passed to the `documentation-synthesizer` agent in a single call and `answer` is populated with a composed prose response citing evidence inline as `[chunk_id]` markers
- [x] When `include_answer: false`, `answer` is `null` and no `LLMClient` call is made
- [x] When `include_answer: true` but retrieval returned zero matches, no `LLMClient` call is made; `answer` is a fixed, deterministic "no relevant documentation was found" string, not `null`
- [x] When `include_answer: true` but `SYNTHESIS_ENABLED` is false (deployment kill switch, checked once at request time), no `LLMClient` call is made regardless of the request; `answer` is `null`
- [x] Every citation marker in a synthesized answer is validated against the `chunk_id`s present in the evidence passed to that call; an invalid/unresolvable marker is treated as a synthesis failure
- [x] If the `LLMClient` call errors, times out, or fails citation validation, the request still returns `200` with `results` unaffected, `answer: null`, and `"Answer synthesis failed."` appended to `warnings` — synthesis failure never fails the HTTP request
- [x] A new optional request field `include_results: bool = True` on `QueryRequest`; when `false`, `results` is `[]` (not omitted/null) regardless of synthesis outcome, including on failure — no fallback override
- [x] Evidence `chunk_id`s used for a synthesis call are logged server-side (structlog) on every call, independent of `include_results`
- [x] `LLMClient` adapters exist for `openrouter` (default), `openai`, `anthropic`, and `azure`, selected via `LLM_PROVIDER`, mirroring the `EmbeddingClient` provider/factory pattern; each adapter module documents what remains unverified against a live account for that provider
- [x] The agent only ever receives retrieval-service-provided evidence — it does not perform its own search or call the vector store
- [x] Synthesis is testable via the fake `LLMClient` — a deterministic, validly-cited default response, plus test-only variants that return invalid markers to exercise the citation-validation failure path — without a real LLM call

## Decisions from the 2026-08-22 grilling session

Recorded live so implementation can proceed without re-deriving these. Still-open
points are tracked separately in the session; this section is updated only once a
point is genuinely settled.

1. **Adapter contract (settled):** `LLMClient` stays a Protocol, same shape as
   `EmbeddingClient`. Ship four real, protocol-conforming adapters — OpenRouter,
   OpenAI, Anthropic (Claude), Azure OpenAI — mirroring the embeddings
   provider/factory pattern (`LLM_PROVIDER` env var, one factory function). Only
   one adapter is exercised end-to-end against a live account in this project
   (precedent: `OpenAIEmbeddingClient` already exists today unvalidated against a
   real key, same as `OpenRouterEmbeddingClient` is the validated one). Each
   adapter file gets a short module docstring or comment stating what remains
   unverified for that adapter (e.g. real API key never exercised here, exact
   error-mapping/retry behavior unconfirmed against that provider). Azure uses
   `openai.AsyncAzureOpenAI` from the existing `openai` dependency (no new
   package). Anthropic requires adding the `anthropic` SDK as a new dependency in
   `pyproject.toml`. Still open: which one is the *default* `LLM_PROVIDER` in
   `.env.example` (the one the user will actually configure a real key for).

2. **Skip-synthesis policy (settled):** The agent is invoked whenever
   `include_answer: true` and there is at least one retrieval match, regardless
   of confidence — including `LOW`. The prompt must instruct the model to state
   when evidence is thin/partial rather than fill gaps; confidence itself stays
   retrieval-derived per ticket 9's existing policy, unaffected by synthesis
   outcome. When retrieval returns **zero** matches, the LLM is never called;
   `answer` is set to a fixed, deterministic "no relevant documentation was
   found" string (not `null`), so `include_answer: true` never means "guess" and
   never silently drops to `null` without saying why the client is seeing no
   answer.

3. **Failure/timeout behavior (settled):** A synthesis-call failure or timeout
   never fails the HTTP request. `results` (already-retrieved matches) are
   always returned intact regardless of synthesis outcome — retrieval succeeding
   is independent of synthesis succeeding. On failure: `200`, `answer: null`,
   warning appended (e.g. `"Answer synthesis failed; showing retrieval results
   only."`). No in-request retry loop.

4. **`SYNTHESIS_ENABLED` (settled, pending confirmation):** Proposed that Ticket
   12 enforces the existing unused `Settings.synthesis_enabled` flag itself
   (checked once at request time, before any LLM call), making Ticket 13 purely
   verification/documentation of already-correct behavior rather than new logic.
   **Not yet confirmed by the user** — carried into the next round.

5. **LLM usage/cost auditing (settled):** Out of scope for Ticket 12. Ticket 14's
   embedding-usage audit pattern is not reused as-is — generation auditing is a
   distinct concern (different usage shape: prompt/completion tokens, no
   batching) and gets its own new ticket, not folded into 12 or bolted onto 14's
   existing schema.

6. **`SYNTHESIS_ENABLED` (confirmed):** Point 4 above is confirmed. Ticket 12
   enforces `Settings.synthesis_enabled` itself; ticket 13 becomes
   verification/documentation of already-correct behavior.

7. **Synthesis strategy (settled):** Single LLM call over the bounded evidence
   context, plus programmatic post-response citation validation — every citation
   marker found in the model's output is checked against the `chunk_id`s actually
   present in the evidence passed in; an invalid/hallucinated marker is treated
   as a synthesis failure (falls into point 3's failure path). Validation is a
   local string/regex check against evidence already in memory — no extra network
   call, negligible latency next to the LLM call itself. Map-reduce and
   multi-sample ensemble strategies are explicitly not built now; map-reduce is a
   plausible future ticket if evidence regularly exceeds a model's context
   window.

8. **Default `LLM_PROVIDER` (settled):** `openrouter` is the intended
   real-deployment choice, matching the embedding adapter's free-tier-first
   precedent — but, mirroring `EMBEDDING_PROVIDER`'s own `Settings` default,
   the `Settings.llm_provider` field itself stays `"fake"` so a clean checkout
   needs no API key to run tests. "Default" here means "what an operator sets
   in their real, untracked `.env`," not the code-level fallback. The
   factory/env-var switch (point 1) must still support switching to `openai`
   or `anthropic` by env var alone once real keys for those providers are
   available in another environment — no code change to switch providers,
   only configuration.

9. **`results` visibility (settled):** `results` stays always-present by default
   — the existing, tested contract (`tests/api/test_query*.py` assert this
   unconditionally) is preserved, not reversed. A new optional request field,
   `include_results: bool = True` on `QueryRequest`, lets a caller that wants a
   lean "answer only" payload opt into that themselves; when `false`, `results`
   is `[]` rather than the field being dropped/nulled, keeping the response
   shape stable. Evidence `chunk_id`s used for a synthesis call are logged
   server-side (structlog) on every call regardless of `include_results`, for
   operator traceability independent of what the caller chose to see.

10. **Citation marker format (settled, revised after neighbour-context
    verification):** Inline markers only — `[chunk_id]` in the prose text —
    with no new structured `citations` field. The synthesis context may contain
    bounded neighbouring chunks that are intentionally absent from the public,
    ranked `results` array. Markers therefore identify evidence validated
    server-side, not a caller obligation to resolve every marker. Answer mode
    is an answer-first contract; callers that need independently inspectable
    retrieval evidence can retain the default `include_results: true` response.

11. **Fake `LLMClient` behavior (settled):** Replace the current
    echo-the-question fake with one whose default `generate()` produces a
    deterministic, validly-cited answer (citing the first evidence chunk's
    `chunk_id` it's given), so most tests exercise realistic wiring for free.
    A small number of targeted tests construct a variant (subclass or
    parameterized instance) that returns an invalid/unknown marker specifically
    to exercise the citation-validation failure path from point 7.

12. **`include_results: false` + synthesis failure (settled):** `results` stays
    `[]` — an explicit opt-out is honored even on failure; it is not
    conditionally overridden as a safety net. The failure is still visible to
    the caller through `warnings` regardless of `include_results`. The failure
    warning text is generic and does not assume `results` was returned:
    `"Answer synthesis failed."` (not `"...showing retrieval results only"`,
    which would be false when `include_results: false`).

13. **`SYNTHESIS_MAX_OUTPUT_TOKENS` (settled):** A new, standalone settings field
    (`Settings.synthesis_max_output_tokens`, e.g. `SYNTHESIS_MAX_OUTPUT_TOKENS`
    env var) passed as `max_tokens` on the `LLMClient.generate()` call. It is a
    safety/cost ceiling only, not a target length — the prompt instructs
    completeness without padding, not brevity. Default is deliberately higher
    than a typical chat-answer cap (proposed: `4096`) because this service's
    `answer` output is consumed downstream by another LLM in a larger
    application, which can legitimately need complete implementation detail,
    not a short summary. Server-owned only; not overridable per-request in the
    JSON body, matching the existing "server-owned limits, caller cannot
    override" precedent from ticket 14's embedding controls. Deliberately kept
    separate from ticket 14/16's audit-limit machinery — this is a single
    generation-call parameter, not a budget/cost-ceiling system.

14. **Synthesis prompt as a separate, provider-agnostic file (settled):** The
    documentation-synthesizer's persona/instructions/output-format rules live
    in `src/knowledge_service/llm/prompts/documentation_synthesizer.md`, loaded
    at runtime and used as the system message content for whichever
    `LLMClient` adapter is active. The same file is used regardless of
    `LLM_PROVIDER` — persona and rules stay identical whether the call goes to
    OpenRouter, OpenAI, Anthropic, or Azure; only the adapter/model changes.
    The file is content only: citation validity (ADR 0002) and the output
    token ceiling (point 13) are still enforced in code, not by asking the
    model to self-police.

## Completion notes

Implemented and verified.

## Comments

- New modules: `llm/prompts/documentation_synthesizer.md` (the shared,
  provider-agnostic system prompt), `retrieval/synthesis.py`
  (`synthesize_answer`/`SynthesisResult`/`NO_EVIDENCE_ANSWER`, citation-marker
  validation via regex against the evidence `chunk_id` set), `llm/factory.py`
  plus four new adapters (`llm/openrouter.py`, `llm/openai.py`,
  `llm/anthropic.py`, `llm/azure.py`), `llm/fake.py` rewritten to auto-cite the
  first `chunk_id` it finds in the evidence markup (or a test-supplied
  override, for exercising the invalid-citation failure path).
  `api/query.py` wires `include_answer`/`include_results`/`SYNTHESIS_ENABLED`
  together; `dependencies.py` gained `get_llm_client` and `get_app_settings`
  seams; `main.py` now builds the `LLMClient` and stores `Settings` on
  `app.state` at startup.
- `LLMClient.generate()` gained a required `max_tokens` keyword parameter
  (`SYNTHESIS_MAX_OUTPUT_TOKENS`, default `4096`, server-owned) — this is a
  protocol change from the pre-ticket-12 signature, updated across the fake
  and all four adapters together.
- The prompt file is not a plain source file: it required a
  `llm/prompts/__init__.py` (matching `config/document_types.json`'s existing
  pattern) and a `[tool.hatch.build.targets.wheel.force-include]` entry in
  `pyproject.toml`, since hatchling does not bundle non-Python data files into
  the wheel by default. Verified by building the Docker image fresh and
  reading the prompt file back out of the built image via
  `importlib.resources`.
- Only `openrouter` is exercised in this session's tests via the deterministic
  fake/mocked-SDK pattern already used for the embedding adapters; no adapter
  here has made a real call to a live provider account. A first real
  OpenRouter synthesis call (`LLM_PROVIDER=openrouter` with a real
  `OPENROUTER_API_KEY`) remains an operator-approved verification step, same
  caution as ticket 11's live-ingestion note.
- `tests/api/test_query.py`'s pre-existing
  `test_query_returns_a_cited_result_from_the_ingested_pdf` asserted
  `answer is None`; that assumption predates this ticket (synthesis simply
  didn't exist yet) and is now stale by design, since `include_answer`
  defaults to `true` and the app's default `LLM_PROVIDER=fake` synthesizes a
  validly-cited answer. Updated the assertion rather than the behavior.
- Verification: `uv run pytest -q` — 147 passed (0 skipped, with
  `RUN_PGVECTOR_INTEGRATION=1` against the local Docker Postgres); `uv run
  mypy src tests` — success, 91 source files; `docker build` succeeds with the
  new `anthropic` dependency and the force-included prompt file confirmed
  present and loadable inside the built image.
- Ticket 13 (`SYNTHESIS_ENABLED` kill switch) is implemented here per decision
  6/13's confirmed scope shift — see that ticket for its own
  verification-only closure.
- A `/code-review` pass (Standards + Spec axes) caught two real issues, both
  fixed before this ticket closed: (1) `llm/openrouter.py`'s module docstring
  falsely claimed the adapter was "validated end-to-end against a live
  account" — no adapter has; corrected to match the honest framing the other
  three adapters already used. (2) `retrieval/synthesis.py`'s citation
  validation treated an answer with *zero* citation markers as a failure,
  which silently discarded the prompt's own explicitly-permitted "none of the
  evidence is relevant" response and replaced it with a generic failure
  warning — tightened to only fail on an actually invalid/unresolvable
  marker, matching what decision 7 literally specified. Both fixes are
  covered by updated tests; the full suite (147 passed, mypy clean) was
  re-run after applying them.
- Follow-up review found and resolved a provider-stall gap: synthesis now has a
  server-owned `SYNTHESIS_TIMEOUT_SECONDS` deadline (default 60 seconds). A
  timeout is handled identically to any other synthesis failure: retrieval
  still returns `200`, `answer` is `null`, and the warning is appended.
- The deterministic fake no longer echoes the evidence-bearing request message.
  It returns a question-only response, normalizes ordinary square brackets so
  they cannot be mistaken for citations, and adds only its selected citation
  marker. This keeps `include_results: false` from leaking raw evidence through
  the fake answer and makes bracketed source text safe in default tests.
- Follow-up verification: 23 focused synthesis tests pass, the deterministic
  suite passes with 144 tests and 7 intentionally skipped Docker-only tests,
  and mypy is clean across 91 source files. No provider call was made.
- Docker Compose passes through `LLM_PROVIDER`, `OPENROUTER_LLM_MODEL`, and
  the synthesis controls instead of forcing the fake client. The safe Compose
  default remains `fake`; an operator who sets `LLM_PROVIDER=openrouter` gets
  real OpenRouter-generated answers after recreating the API container.
- Follow-up hardening after live OpenRouter verification: the provider emitted
  visually similar Unicode citation brackets (`【chunk_id】`), which the original
  ASCII-only validator did not see. Synthesis now canonicalizes the common
  Unicode/full-width bracket pairs to `[chunk_id]` before validation and returns
  that canonical form to callers. A substantive answer without at least one
  valid evidence citation now fails safely; the fixed `No relevant documentation
  was found for this question.` abstention remains the sole permitted uncited
  response. The shared prompt is also now source-only and concise: code may not
  invent classes, entry points, imports, framework setup, or language
  conventions absent from evidence, and answers omit generic introductions and
  evidence-selection narration unless requested.
