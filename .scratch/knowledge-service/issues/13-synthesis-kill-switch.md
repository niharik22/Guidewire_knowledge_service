# 13: SYNTHESIS_ENABLED kill switch

**What to build:** A service-level `SYNTHESIS_ENABLED` environment variable that, when false, suppresses all synthesis calls regardless of what any individual request's `include_answer` flag asks for — a hard override above the per-request toggle.

**Blocked by:** 12 (synthesis agent + include_answer toggle)

**Status:** implemented (as part of ticket 12)

- [x] A `SYNTHESIS_ENABLED` environment variable, when set to false, suppresses all synthesis calls regardless of each request's `include_answer` value
- [x] With the kill switch off, `answer` is always `null` and no `LLMClient` call is made, even when a caller sets `include_answer: true`
- [x] The kill switch is read once at service configuration time (per ticket 01's config loading), not per-request

## Comments

- During ticket 12's grilling session, the team decided ticket 12 would
  enforce `Settings.synthesis_enabled` itself rather than shipping the setting
  unused (see ticket 12, decision 6/13) — a documented setting that silently
  does nothing was judged worse than finishing the trivial boolean check
  early. This ticket's three criteria are therefore already satisfied by
  ticket 12's implementation in `api/query.py`
  (`if request.include_answer and settings.synthesis_enabled: ...`), reading
  `Settings` once via the `get_app_settings` dependency seam.
- Verified directly by
  `tests/api/test_query_synthesis.py::test_synthesis_enabled_false_forces_answer_null_even_with_matches`,
  which asserts `answer is None` with a kill-switch-off, matches-present
  request, using an `LLMClient` that raises if it is ever called (proving no
  call happens, not just that the response looks right).
- No separate code change was made under this ticket number; it exists as a
  record that the behavior was verified and intentionally not left as a
  second implementation pass.
