# Synthesis prompt lives in a separate markdown file, shared across all `LLMClient` adapters

The documentation-synthesizer agent's persona, instructions, and required
output format (cite with `[chunk_id]`, state when evidence is thin, don't
invent, write complete answers without padding) are authored in
`src/knowledge_service/llm/prompts/documentation_synthesizer.md`, loaded at
runtime as the system message, rather than embedded as a Python string
constant inside the synthesis code. The same file is used for every
`LLMClient` adapter (OpenRouter, OpenAI, Anthropic, Azure) — switching
`LLM_PROVIDER` changes which model executes the prompt, never what the prompt
says. This keeps the agent's behavior human-readable and editable
independent of adapter code, and guarantees provider-swap doesn't silently
change behavior through prompt drift. The file is content only: it does not
replace code-level enforcement — citation-marker validity (ADR 0002) and the
`SYNTHESIS_MAX_OUTPUT_TOKENS` ceiling are still checked/applied in code, not
left to the model to self-police. Note this is a different "agent" concept
from `docs/agents/` at the repo root, which configures Claude Code's own
tooling for working on this repo, not the runtime query-answering agent.
