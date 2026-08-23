# 12: Synthesis agent + include_answer toggle

**What to build:** The `documentation-synthesizer` agent, built as a first-class part of this service rather than deferred. When `include_answer: true` (the default) on `POST /v1/knowledge/query`, the already-retrieved top-K results are handed to the agent and `answer` is populated with a composed, cited prose response. When `false`, `answer` stays `null` and no LLM call happens.

**Blocked by:** 06 (metadata filters on query), 08 (neighbouring-chunk context expansion)

**Status:** ready-for-agent

- [ ] When `include_answer: true` (default) on `POST /v1/knowledge/query`, the retrieval service's top-K ranked anchors plus their bounded neighbouring context are passed to the `documentation-synthesizer` agent and `answer` is populated with a composed, cited prose response
- [ ] When `include_answer: false`, `answer` is `null` and no `LLMClient` call is made
- [ ] The agent only ever receives retrieval-service-provided evidence — it does not perform its own search or call the vector store
- [ ] Synthesis is testable via the fake `LLMClient` (deterministic canned output) without a real LLM call
