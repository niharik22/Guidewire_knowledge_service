# 14: Embedding usage, cost budgets, and audit trail

**What to build:** Every real embedding-provider request made by query retrieval or ingestion produces a provider-neutral usage event. Events are correlated with the existing request or ingestion-run correlation ID and make token consumption, provider/model choice, and cost auditable without logging prompts, embeddings, API keys, or document text. Server-owned limits prevent callers from bypassing configured usage and spend controls.

**Blocked by:** 01 (provider abstractions and structured logging), 10 (incremental ingestion)

**Status:** ready-for-agent

- [ ] The embedding abstraction exposes a provider-neutral result or callback carrying embeddings plus usage metadata: provider, model, input count, input tokens when the provider supplies them, and provider-reported billed cost when supplied
- [ ] The fake embedding adapter returns deterministic usage metadata so default tests make no network call and can assert usage behavior
- [ ] Every real provider request emits one structured `embedding_usage_recorded` event with correlation ID, operation (`query` or `ingestion`), provider, model, input count, token count when known, billed cost when known, and whether a configured limit was applied; logs never contain API keys, raw input text, or embedding vectors
- [ ] Usage events are persisted in Postgres with a stable event ID and timestamp, enabling aggregation by correlation ID, operation, provider, model, and time range
- [ ] Query-time and ingestion-time embedding calls both record events; batched ingestion creates one event per provider request rather than one ambiguous aggregate
- [ ] Server configuration read at startup defines hard per-query input/call limits and ingestion-run token/call limits. These limits are not caller-supplied request fields and a rejected request/run creates an auditable limit-exceeded event
- [ ] Optional cost ceilings use an explicitly configured, versioned model rate card plus a conservative pre-dispatch token estimate. Estimated cost and provider-reported billed cost are stored as separate fields and never presented as the same value
- [ ] When a provider cannot supply token/cost metadata, the event records those fields as unknown while token/call limits and audit correlation still operate
- [ ] Isolated tests cover OpenRouter-style reported usage, missing provider usage, query and ingestion operation labels, persistence shape, and limit rejection with the fake adapter; a Postgres integration test verifies persisted aggregation data

**Out of scope:** Changing OpenRouter pricing, exposing internal cost data in the public query response, caller-controlled budget overrides, or a human-facing spend dashboard. Those can consume the persisted audit events later.

## Comments

- Created after validating that each semantic or hybrid query makes one question-embedding provider call, while hybrid's PostgreSQL lexical branch makes none.
- This is deliberately separate from Ticket 07: it spans the provider abstraction, query retrieval, ingestion, logging, persistence, and operator controls. It should be scheduled before Ticket 11 so HTTP-triggered ingestion has auditable safeguards from its first release.
- Hard cost blocking requires a configured rate card and a conservative pre-dispatch estimate; provider-reported billed cost remains the audit source of truth after a request completes.
