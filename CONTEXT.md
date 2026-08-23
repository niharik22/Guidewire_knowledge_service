# GW Knowledge Service

A local, product-agnostic knowledge service for Guidewire documentation: it
canonicalizes raw PDFs/Markdown, indexes them for lexical and semantic
retrieval, and answers cited queries over HTTP.

## Language

**Documentation-synthesizer agent**:
The component that turns retrieval-provided evidence into the `answer` field
on a query. It receives only evidence the retrieval service already found
(ranked anchors plus bounded neighbouring context) — it never searches and
never calls the vector store itself. "Agent" here means a single LLM-backed
synthesis step, not a tool-using/multi-turn agent.
_Avoid_: synthesizer, answer generator, LLM agent

**LLMClient**:
The swappable-provider protocol behind the documentation-synthesizer agent,
directly analogous to `EmbeddingClient`. Concrete adapters (OpenRouter,
OpenAI, Anthropic, Azure OpenAI) implement it; synthesis code depends only on
the protocol, never a specific provider SDK.

**Synthesis** (vs. **retrieval**):
Two distinct query pipeline stages. Retrieval finds and ranks evidence and
always runs. Synthesis is the optional, later step that asks an `LLMClient`
to compose prose from evidence retrieval already found. Retrieval succeeding
is independent of synthesis succeeding: a synthesis failure never hides or
invalidates retrieval results. The synthesized `answer` is not only for a
human reader — it is consumed downstream by another LLM in the larger
application this service is part of, which is why output length is bounded
only by a generous safety ceiling (`SYNTHESIS_MAX_OUTPUT_TOKENS`), not tuned
for brevity.

**Citation marker**:
The inline `[chunk_id]` token a synthesized answer uses to point at the
evidence chunk a sentence draws from. It is validated server-side against the
full synthesis evidence context, which can include bounded neighbouring chunks
not returned in the public ranked `results` array. There is no separate
structured citations field, and callers are not required to resolve every
marker in answer mode.
_Avoid_: footnote, source tag, reference

**`include_results`**:
Per-request opt-out (default `true`) for a lean response with `results: []`.
Independent of `include_answer` — whether the caller sees raw evidence and
whether synthesis ran are separate choices. Honored even when synthesis
fails; never overridden as a fallback safety net.

**`SYNTHESIS_ENABLED`** (kill switch):
A deployment-level override, read once at service configuration time, that
suppresses all synthesis calls regardless of any individual request's
`include_answer` value. Distinct from `include_answer`, which is a
per-request opt-in/out — the kill switch is a hard "no" above it.
_Avoid_: synthesis flag, LLM toggle

**Demo Console**:
A local, human-facing web client for demonstrating the Knowledge Service's
existing query API. It is a read-only API consumer: it does not own
retrieval, synthesis, credentials, ingestion, or audit data. Its purpose is
to make the same request/response contract usable by a person during a demo.
_Avoid_: dashboard, admin console, alternate knowledge service

**Embedding-usage audit** (vs. **generation-usage audit**):
Two distinct audit trails, not one shared schema. Embedding-usage audit
covers `EmbeddingClient` calls (batched, `input_count`-shaped). Generation-
usage audit covers `LLMClient` synthesis calls (one call per query,
prompt/completion-token-shaped). Always check which client a "usage audit"
reference belongs to before assuming the schema.
