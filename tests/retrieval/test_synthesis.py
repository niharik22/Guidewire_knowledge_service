import asyncio

from knowledge_service.llm.client import LLMResponse, Message
from knowledge_service.llm.fake import FakeLLMClient
from knowledge_service.retrieval.context import EvidenceContextBuilder
from knowledge_service.retrieval.synthesis import NO_EVIDENCE_ANSWER, synthesize_answer
from knowledge_service.vector_store.fake import InMemoryVectorStore
from knowledge_service.vector_store.store import VectorMatch, VectorRecord


def _record(chunk_id: str, *, text: str, chunk_index: int = 0) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk_id,
        document_id="guide-a",
        title="Integration guide",
        product="PolicyCenter",
        document_type="Integ",
        version="2026.07.0",
        section="Externalized schemas",
        page=1,
        source_path="guide.md",
        checksum="checksum",
        extraction_method="text",
        text=text,
        embedding=[1.0, 0.0],
        chunk_index=chunk_index,
    )


async def _evidence_for(*records: VectorRecord) -> tuple[list[VectorMatch], object]:
    store = InMemoryVectorStore()
    await store.upsert(list(records))
    matches = [VectorMatch(record=record, score=0.9) for record in records]
    evidence = await EvidenceContextBuilder(store).prepare(matches)
    return matches, evidence


async def test_synthesizes_a_validly_cited_answer_from_the_fake_llm() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=FakeLLMClient(),
        max_output_tokens=512,
    )

    assert result.answer is not None
    assert "[c1]" in result.answer
    assert result.warning is None


async def test_treats_an_unresolvable_citation_marker_as_synthesis_failure() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))
    llm_client = FakeLLMClient(citation_chunk_id="not-a-real-chunk")

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=llm_client,
        max_output_tokens=512,
    )

    assert result.answer is None
    assert result.warning == "Answer synthesis failed."


async def test_an_answer_with_no_citations_at_all_succeeds_not_fails() -> None:
    """The fixed no-evidence answer is the only permitted uncited response."""
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))

    class NoCitationLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            return LLMResponse(content=NO_EVIDENCE_ANSWER)

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=NoCitationLLMClient(),
        max_output_tokens=512,
    )

    assert result.answer == NO_EVIDENCE_ANSWER
    assert result.warning is None


async def test_treats_an_uncited_substantive_answer_as_a_synthesis_failure() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))

    class NoCitationLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            return LLMResponse(content="Set genExternalSchemas=true in your config.")

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=NoCitationLLMClient(),
        max_output_tokens=512,
    )

    assert result.answer is None
    assert result.warning == "Answer synthesis failed."


async def test_normalizes_unicode_citation_brackets_before_validation() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))

    class UnicodeCitationLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            return LLMResponse(content="Set the flag. 【c1】")

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=UnicodeCitationLLMClient(),
        max_output_tokens=512,
    )

    assert result.answer == "Set the flag. [c1]"
    assert result.warning is None


async def test_rejects_an_unknown_unicode_citation_after_normalization() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))

    class UnicodeCitationLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            return LLMResponse(content="Set the flag. 【unknown】")

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=UnicodeCitationLLMClient(),
        max_output_tokens=512,
    )

    assert result.answer is None
    assert result.warning == "Answer synthesis failed."


async def test_treats_an_llm_error_as_synthesis_failure_not_a_raised_exception() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))

    class FailingLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            raise RuntimeError("provider unavailable")

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=FailingLLMClient(),
        max_output_tokens=512,
    )

    assert result.answer is None
    assert result.warning == "Answer synthesis failed."


async def test_treats_a_hung_llm_call_as_a_synthesis_failure() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))

    class HangingLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=HangingLLMClient(),
        max_output_tokens=512,
        timeout_seconds=0.01,
    )

    assert result.answer is None
    assert result.warning == "Answer synthesis failed."


async def test_treats_a_cancelled_llm_call_as_a_synthesis_failure() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))

    class CancelledLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            raise asyncio.CancelledError()

    result = await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=CancelledLLMClient(),
        max_output_tokens=512,
    )

    assert result.answer is None
    assert result.warning == "Answer synthesis failed."


async def test_fake_synthesis_handles_brackets_without_invalid_citation_failure() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set [enable] to true."))

    result = await synthesize_answer(
        question="How does [enable] work?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=FakeLLMClient(),
        max_output_tokens=512,
        timeout_seconds=1,
    )

    assert result.answer is not None
    assert "[c1]" in result.answer
    assert result.warning is None


async def test_passes_the_configured_max_output_tokens_through_to_the_llm_call() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))
    captured: dict[str, object] = {}

    class CapturingLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            captured["max_tokens"] = max_tokens
            return LLMResponse(content="Set the flag. [c1]")

    await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=CapturingLLMClient(),
        max_output_tokens=777,
    )

    assert captured["max_tokens"] == 777


async def test_user_message_includes_evidence_chunk_ids_document_page_and_section() -> None:
    matches, evidence = await _evidence_for(_record("c1", text="Set genExternalSchemas=true."))
    captured: dict[str, object] = {}

    class CapturingLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            captured["messages"] = messages
            return LLMResponse(content="Set the flag. [c1]")

    await synthesize_answer(
        question="How do I enable it?",
        matches=matches,
        evidence_context=evidence,  # type: ignore[arg-type]
        llm_client=CapturingLLMClient(),
        max_output_tokens=512,
    )

    messages = captured["messages"]
    assert isinstance(messages, list)
    user_message = next(m for m in messages if m.role == "user")
    assert 'chunk_id="c1"' in user_message.content
    assert 'document="guide-a"' in user_message.content
    assert 'page="1"' in user_message.content
    assert 'section="Externalized schemas"' in user_message.content
    assert "Set genExternalSchemas=true." in user_message.content
    assert "How do I enable it?" in user_message.content
    system_message = next(m for m in messages if m.role == "system")
    assert "documentation-synthesizer" in system_message.content.lower()
    assert "Do not add classes, entry points, imports" in system_message.content
    assert "Be direct and concise" in system_message.content


def test_no_evidence_answer_is_a_fixed_deterministic_string() -> None:
    assert NO_EVIDENCE_ANSWER == "No relevant documentation was found for this question."
