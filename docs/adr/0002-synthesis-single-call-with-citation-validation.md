# Synthesis is one LLM call with post-response citation validation, not map-reduce or ensemble

Ticket 12 considered three strategies for turning evidence into a cited
answer: a single LLM call over the bounded evidence context; map-reduce
(a "map" call per evidence window, then a "reduce" call to compose); and a
multi-sample ensemble (2+ independent completions, picked or merged by a
judge call). We chose a single call, plus a programmatic post-response check
that validates every citation marker in the model's output against the
`chunk_id`s actually present in the evidence passed in — an invalid or
unresolvable marker is treated as a synthesis failure (see ticket 12's
failure-handling contract), not silently kept or stripped. This closes the
hallucinated-citation risk at roughly the same cost as the naive single-call
approach: validation is a local check against evidence already in memory, no
extra network call. Map-reduce was rejected for now because evidence is
already bounded to ~12,000 characters by ticket 8's `EvidenceContextBuilder`
and multiplying LLM calls per query isn't justified until evidence regularly
exceeds a model's context window — worth revisiting if that becomes true.
Ensemble/judge strategies were rejected because they cost 2-3x latency per
query for a marginal robustness gain, and they edge toward the kind of
LLM-reranking complexity the project spec explicitly excludes.
