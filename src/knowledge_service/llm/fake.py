import re
from decimal import Decimal

from .client import GenerationUsage, LLMResponse, Message

_CHUNK_ID_PATTERN = re.compile(r'chunk_id="([^"]+)"')


class FakeLLMClient:
    """Deterministic LLMClient for tests: returns a canned response derived from the last user
    message, with no network call and no real synthesis.

    By default it cites the first evidence chunk_id it finds in the message (matching the
    ``<evidence chunk_id="...">`` markup synthesis code builds), so most tests exercise a
    realistically-cited response for free. ``citation_chunk_id`` lets a test force a specific
    (including invalid/unknown) marker to exercise the citation-validation failure path.
    """

    def __init__(self, *, citation_chunk_id: str | None = None) -> None:
        self._citation_chunk_id_override = citation_chunk_id

    @property
    def provider(self) -> str:
        return "fake"

    @property
    def model(self) -> str:
        return "deterministic"

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
        last_user_message = next((m.content for m in reversed(messages) if m.role == "user"), "")
        chunk_id = self._citation_chunk_id_override or _first_evidence_chunk_id(last_user_message)
        # Do not echo the evidence-bearing request message: that would leak document text when
        # callers use include_results=false. Square brackets are reserved for citation markers,
        # so normalise them in the echoed question to keep the fake response validly cited.
        question = _question_from_user_message(last_user_message)
        content = f"Fake answer for: {question}" if question else "Fake answer."
        if chunk_id is not None:
            content = f"{content} [{chunk_id}]"
        return LLMResponse(
            content=content,
            usage=GenerationUsage(
                provider=self.provider,
                model=self.model,
                billed_cost_usd=Decimal("0"),
            ),
        )


def _first_evidence_chunk_id(text: str) -> str | None:
    match = _CHUNK_ID_PATTERN.search(text)
    return match.group(1) if match else None


def _question_from_user_message(text: str) -> str:
    question, _, _ = text.partition("\n\nEvidence:")
    if question.startswith("Question: "):
        question = question.removeprefix("Question: ")
    return question.replace("[", "(").replace("]", ")")
