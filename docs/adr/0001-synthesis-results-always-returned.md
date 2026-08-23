# Retrieval `results` stay always-returned by default; synthesis citations are inline markers, not a structured field

Ticket 12 (synthesis agent) considered omitting `results` from the query
response whenever `answer` synthesizes successfully, on the reasoning that a
grounded, cited answer makes the raw chunks redundant. We rejected this: it
would reverse an established, tested contract (`results` as the durable,
always-present evidence layer, with synthesis as a derived convenience on
top — established in tickets 2/8) purely based on synthesis outcome, and it
would remove a caller's ability to verify an answer against its source text,
which matters most exactly when confidence is low. Instead, `results` stays
always-present by default, and a new opt-in request field, `include_results:
bool = True`, lets a caller that wants a lean payload ask for `results: []`
themselves — honored even if synthesis then fails, never overridden as a
fallback safety net. Because `results` remains default-on, a synthesized
answer cites evidence with inline `[chunk_id]` markers rather than a separate
structured `citations` field. Synthesis may use bounded neighbouring chunks
internally, so an inline marker can identify internal evidence that is not in
the public ranked `results` list; callers are not required to resolve every
marker, because the generated answer—not a complete evidence bundle—is the
intended answer-mode contract.
