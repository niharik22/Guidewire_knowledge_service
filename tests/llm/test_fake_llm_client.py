from knowledge_service.llm.client import Message
from knowledge_service.llm.fake import FakeLLMClient


def _evidence_message(chunk_id: str, text: str) -> str:
    return f'<evidence chunk_id="{chunk_id}" document="doc" page="1" section="Config">\n{text}\n</evidence>'


async def test_returns_a_deterministic_response_for_the_same_input() -> None:
    client = FakeLLMClient()
    messages = [Message(role="user", content="What is the retry policy?")]

    first = await client.generate(messages=messages, max_tokens=512)
    second = await client.generate(messages=messages, max_tokens=512)

    assert first == second


async def test_response_reflects_the_latest_user_message() -> None:
    client = FakeLLMClient()
    messages = [
        Message(role="system", content="You are a documentation assistant."),
        Message(role="user", content="What is the retry policy?"),
    ]

    response = await client.generate(messages=messages, max_tokens=512)

    assert "retry policy" in response.content


async def test_default_response_cites_the_first_evidence_chunk_id() -> None:
    client = FakeLLMClient()
    question = f"Question: How is genExternalSchemas enabled?\n\nEvidence:\n{_evidence_message('c3f1a9', 'Set the flag.')}"
    messages = [Message(role="user", content=question)]

    response = await client.generate(messages=messages, max_tokens=512)

    assert "[c3f1a9]" in response.content


async def test_default_response_does_not_echo_evidence_or_bracketed_question_text() -> None:
    client = FakeLLMClient()
    question = (
        "Question: How does [enable] work?\n\nEvidence:\n"
        f"{_evidence_message('c3f1a9', 'Do not expose [this evidence] in the answer.')}"
    )

    response = await client.generate(
        messages=[Message(role="user", content=question)], max_tokens=512
    )

    assert "[c3f1a9]" in response.content
    assert "[enable]" not in response.content
    assert "Do not expose [this evidence]" not in response.content


async def test_response_has_no_citation_when_no_evidence_is_present() -> None:
    client = FakeLLMClient()
    messages = [Message(role="user", content="What is the retry policy?")]

    response = await client.generate(messages=messages, max_tokens=512)

    assert "[" not in response.content


async def test_citation_chunk_id_override_cites_the_configured_marker_instead() -> None:
    client = FakeLLMClient(citation_chunk_id="not-a-real-chunk")
    question = f"Question: How is genExternalSchemas enabled?\n\nEvidence:\n{_evidence_message('c3f1a9', 'Set the flag.')}"
    messages = [Message(role="user", content=question)]

    response = await client.generate(messages=messages, max_tokens=512)

    assert "[not-a-real-chunk]" in response.content
    assert "[c3f1a9]" not in response.content
