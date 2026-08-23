# 15: Query input-size validation

**What to build:** Validate the size of an incoming query question before attempting semantic or hybrid retrieval's embedding-provider call. The service returns a clear client error for an oversized question instead of relying on a provider-specific maximum-input error or spending an avoidable embedding request.

**Blocked by:** 01 (embedding-provider abstraction), 14 (embedding usage audit)

**Status:** ready-for-human

- [x] The query endpoint keeps `question` required and rejects a question that exceeds a server-owned, model-aware input-size limit before any `EmbeddingClient` call
- [x] The client receives HTTP `400` with a stable, helpful explanation of the accepted limit; no provider error or raw provider response leaks through
- [x] The configured validation limit is distinct from Ticket 14's per-operation token/call/cost budgets: it protects one question against the selected embedding model's maximum input size
- [x] The limit is documented and configurable at service startup, rather than being supplied or overridden by a caller; its default is safe for the configured embedding model
- [x] Rejection is structured-logged with correlation ID and safe size metadata only; it never logs question text, API keys, embeddings, or vectors
- [x] Semantic and hybrid requests both follow this validation path; lexical-only retrieval remains free to evolve independently because it does not require a question embedding
- [x] Isolated API tests prove an oversized semantic and hybrid question produce `400` with zero embedding calls, while an accepted question retains the current response contract

**Out of scope:** Automatic text truncation, changing provider/model selection, caller-controlled size overrides, or trying to infer a third-party model's tokenizer at runtime. The implementation should fail clearly rather than silently altering the user's question.

## Comments

- Created after confirming that a longer question only embeds the query (it does not re-embed indexed documents), but can exceed the provider model's own input maximum when Ticket 14's service-owned audit limits are disabled.
- Deferred intentionally: select the exact server configuration name/default together with the active embedding model's documented maximum when this ticket is scheduled.

### 2026-08-23: implementation notes from reviewing tickets 12/13/16 against this ticket

Confirmed this ticket is still needed and not made redundant by anything built
since — `EmbeddingUsageAuditor` (ticket 14) already does a preflight
byte-length check before dispatch, but it is a generic **budget**
(`EMBEDDING_QUERY_MAX_INPUT_TOKENS`, default 4096 bytes, disableable via
`EMBEDDING_LIMITS_ENABLED=false`), not a model-aware hard ceiling, and on
breach it returns **429** — the wrong signal for "this question is
fundamentally too long," which is exactly what this ticket's checkbox list
already calls for (`400`, distinct from Ticket 14's budgets). Nothing about
that changes what's still missing here.

Concrete plan, to save re-deriving this when the ticket is picked up:

1. **Reuse `EmbeddingClient.max_input_bytes` as the primary limit source,
   don't invent a disconnected constant.** It already exists on the
   `EmbeddingClient`/`UsageReportingEmbeddingClient` Protocol
   (`src/knowledge_service/embeddings/client.py:29`) and is already threaded
   onto the auditor (`self.max_input_bytes = provider.max_input_bytes` in
   `embeddings/audit.py:95`) — currently unused for anything in the query
   path. OpenRouter's configured LFM model already declares `400` bytes
   there (`embeddings/openrouter.py`); OpenAI/fake declare `None` (no known
   hard limit). Deriving the default from the *actually configured* adapter
   is more "safe for the configured embedding model" (checkbox 4) than a
   hand-picked Settings value that can silently drift out of sync with
   whichever model is really active.
2. **When the active adapter reports `max_input_bytes=None`,** no limit is
   enforced unless an operator sets an override (below) — this is an
   existing, legitimate state in this codebase already (`FakeEmbeddingClient`
   and `OpenAIEmbeddingClient` both declare `None` today), not a gap to
   paper over with an invented number.
3. **Optional operator override, to tighten only, not to replace the
   adapter's own ceiling** — e.g. `QUERY_MAX_INPUT_BYTES: int | None = None`
   in `Settings`. If set, use `min(adapter_max, override)` when the adapter
   has a known max; if the adapter has none, the override alone applies.
   Never let a caller supply this in the request body (checkbox 4 already
   rules that out).
4. **One check point, not two.** `SemanticRetriever` and `HybridRetriever`
   both call `self._embedding_client.embed([question])` identically
   (`retrieval/semantic.py:25`, `retrieval/hybrid.py:35`) — validating inside
   both classes would duplicate the same check. Validate once in
   `api/query.py`, before `build_retriever(...)`/`retriever.retrieve(...)` is
   even called. This also makes the "zero embedding calls" test requirement
   (checkbox 7) trivial to prove for both search modes from one call site,
   and keeps lexical-only retrieval unaffected by construction (checkbox 6)
   since nothing here runs unless a mode that embeds is selected.
5. **New exception type, new HTTP mapping.** Add e.g.
   `QuestionTooLargeError` (mirroring `EmbeddingLimitExceededError`'s shape)
   raised by the validation helper; catch it in `query.py` and return `400`
   with the configured limit in the message — kept entirely separate from
   the existing `EmbeddingLimitExceededError`/`429` path so the two failure
   modes stay distinguishable to a caller.
6. **Logging:** reuse the existing UTF-8-byte-length estimate convention
   already established in `embeddings/audit.py::_estimate_input_tokens` for
   consistency, log only the byte length and the configured limit plus
   correlation ID — never the question text (checkbox 5).

### 2026-08-23: implementation completed

- Added one API-boundary validation seam in `embeddings/query_validation.py`.
  It compares the question's UTF-8 byte length with the active adapter's
  `max_input_bytes`, so changing providers changes the default ceiling with
  the adapter rather than leaving a stale global value behind.
- Added optional startup-only `QUERY_MAX_INPUT_BYTES`. It can only tighten an
  adapter-declared limit (`min(adapter, configured)`); for an adapter that
  does not declare a limit, it becomes the explicit operator limit.
- Oversize requests return `400` before a retriever is built or an embedding
  operation begins. The structured rejection log carries only the correlation
  ID, byte count, and effective limit.
- Added isolated semantic/hybrid zero-call tests, override and accepted-query
  contract tests, plus settings validation. Focused tests and type checking
  pass; full-suite and review results are recorded with the implementation.

### 2026-08-23: final verification and review

- Full verification: `env -u EMBEDDING_PROVIDER -u LLM_PROVIDER uv run pytest -q`
  passed (**165 passed, 7 skipped**); `uv run mypy src tests` passed for all
  95 source files; `git diff --check` is clean. The two provider variables
  are unset only for this test command so deterministic default-provider
  assertions are not affected by an operator's real shell configuration.
- Required standards/spec review found and resolved two implementation gaps:
  Docker Compose now passes `QUERY_MAX_INPUT_BYTES` to the API container, and
  `OpenRouterEmbeddingClient` declares the 400-byte limit only for the known
  LFM model. Unknown OpenRouter models report no adapter hard limit unless
  the operator configures `QUERY_MAX_INPUT_BYTES` explicitly.
