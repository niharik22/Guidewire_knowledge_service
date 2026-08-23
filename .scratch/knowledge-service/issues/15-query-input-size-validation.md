# 15: Query input-size validation

**What to build:** Validate the size of an incoming query question before attempting semantic or hybrid retrieval's embedding-provider call. The service returns a clear client error for an oversized question instead of relying on a provider-specific maximum-input error or spending an avoidable embedding request.

**Blocked by:** 01 (embedding-provider abstraction), 14 (embedding usage audit)

**Status:** needs-triage

- [ ] The query endpoint keeps `question` required and rejects a question that exceeds a server-owned, model-aware input-size limit before any `EmbeddingClient` call
- [ ] The client receives HTTP `400` with a stable, helpful explanation of the accepted limit; no provider error or raw provider response leaks through
- [ ] The configured validation limit is distinct from Ticket 14's per-operation token/call/cost budgets: it protects one question against the selected embedding model's maximum input size
- [ ] The limit is documented and configurable at service startup, rather than being supplied or overridden by a caller; its default is safe for the configured embedding model
- [ ] Rejection is structured-logged with correlation ID and safe size metadata only; it never logs question text, API keys, embeddings, or vectors
- [ ] Semantic and hybrid requests both follow this validation path; lexical-only retrieval remains free to evolve independently because it does not require a question embedding
- [ ] Isolated API tests prove an oversized semantic and hybrid question produce `400` with zero embedding calls, while an accepted question retains the current response contract

**Out of scope:** Automatic text truncation, changing provider/model selection, caller-controlled size overrides, or trying to infer a third-party model's tokenizer at runtime. The implementation should fail clearly rather than silently altering the user's question.

## Comments

- Created after confirming that a longer question only embeds the query (it does not re-embed indexed documents), but can exceed the provider model's own input maximum when Ticket 14's service-owned audit limits are disabled.
- Deferred intentionally: select the exact server configuration name/default together with the active embedding model's documented maximum when this ticket is scheduled.
