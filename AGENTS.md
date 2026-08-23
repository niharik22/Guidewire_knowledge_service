# AGENTS.md

## Agent skills

### Issue tracker

Issues and specs live as markdown files under `.scratch/<feature>/` in this repo. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical roles (needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Secrets

Treat `.env` and `.env.*` files as opaque secret stores. Use variable names from `.env.example` or supplied environment configuration; do not read, print, edit, stage, or commit actual environment files. Confirm only `.env.example` is staged when a change touches environment configuration.
