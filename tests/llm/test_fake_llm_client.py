from knowledge_service.llm.client import Message
from knowledge_service.llm.fake import FakeLLMClient


async def test_returns_a_deterministic_response_for_the_same_input() -> None:
    client = FakeLLMClient()
    messages = [Message(role="user", content="What is the retry policy?")]

    first = await client.generate(messages=messages)
    second = await client.generate(messages=messages)

    assert first == second


async def test_response_reflects_the_latest_user_message() -> None:
    client = FakeLLMClient()
    messages = [
        Message(role="system", content="You are a documentation assistant."),
        Message(role="user", content="What is the retry policy?"),
    ]

    response = await client.generate(messages=messages)

    assert "retry policy" in response.content
