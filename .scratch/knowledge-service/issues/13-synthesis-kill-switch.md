# 13: SYNTHESIS_ENABLED kill switch

**What to build:** A service-level `SYNTHESIS_ENABLED` environment variable that, when false, suppresses all synthesis calls regardless of what any individual request's `include_answer` flag asks for — a hard override above the per-request toggle.

**Blocked by:** 12 (synthesis agent + include_answer toggle)

**Status:** ready-for-agent

- [ ] A `SYNTHESIS_ENABLED` environment variable, when set to false, suppresses all synthesis calls regardless of each request's `include_answer` value
- [ ] With the kill switch off, `answer` is always `null` and no `LLMClient` call is made, even when a caller sets `include_answer: true`
- [ ] The kill switch is read once at service configuration time (per ticket 01's config loading), not per-request
