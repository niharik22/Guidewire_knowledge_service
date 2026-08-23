# 16: Generation (LLM synthesis) usage audit

**What to build:** A structured audit trail for `documentation-synthesizer` /
`LLMClient` calls, parallel in spirit to ticket 14's embedding-usage audit but
with its own schema — generation usage is a genuinely different shape (prompt
tokens vs. completion tokens, no batching, one call per query rather than
many-per-ingestion) and is not folded into ticket 14's existing audit table or
event shape.

**Blocked by:** 12 (synthesis agent + `include_answer` toggle)

**Status:** needs-triage (deferred until 12 ships; not scoped in detail yet)

**Origin:** Raised during the 2026-08-22 grilling session for ticket 12. The
user explicitly wants LLM generation cost/usage visibility distinct from
embedding usage, but design of this ticket (exact fields, whether a rate-card /
budget-ceiling concept like ticket 14's applies to generation calls, whether
failed/citation-invalidated calls still get an audit event) was intentionally
not settled during that session and needs its own grilling pass before
`ready-for-agent`.

- [ ] Every actual `LLMClient.generate()` call gets a structured, correlation-ID-tagged audit event (provider, model, operation=`synthesis`), persisted the same way ticket 14's embedding events are (structured log + Postgres)
- [ ] The audit event schema is generation-shaped: prompt/completion token counts when the provider reports them, not embedding's `input_count`/batch shape
- [ ] Audit events never contain the question text, evidence/chunk text, the composed answer, or API keys — same privacy bar as ticket 14
- [ ] Open for a future grilling pass: whether generation gets its own budget/rate-card ceiling controls analogous to ticket 14's `EMBEDDING_*_MAX_*` settings, and whether a citation-validation failure (ticket 12, decision 7) still produces an audit event (it made a real provider call and should probably still be counted)
