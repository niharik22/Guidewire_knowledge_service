from types import SimpleNamespace

from knowledge_service.llm.anthropic import AnthropicLLMClient
from knowledge_service.llm.client import Message


async def test_generate_separates_the_system_message_and_returns_text_content() -> None:
    captured: dict[str, object] = {}

    async def create(**kwargs: object) -> SimpleNamespace:
        captured.update(kwargs)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="Set the flag [c1]."), ],
            model="provider-model",
            usage=SimpleNamespace(input_tokens=12, output_tokens=8),
        )

    client = AnthropicLLMClient("test-key", "test-model")
    client._client = SimpleNamespace(  # type: ignore[assignment]
        messages=SimpleNamespace(create=create)
    )

    response = await client.generate(
        messages=[
            Message(role="system", content="You are a synthesizer."),
            Message(role="user", content="How do I enable it?"),
        ],
        max_tokens=256,
    )

    assert response.content == "Set the flag [c1]."
    assert captured["model"] == "test-model"
    assert captured["max_tokens"] == 256
    assert captured["system"] == "You are a synthesizer."
    assert captured["messages"] == [{"role": "user", "content": "How do I enable it?"}]
    assert response.usage is not None
    assert response.usage.model == "provider-model"
    assert response.usage.prompt_tokens == 12
    assert response.usage.completion_tokens == 8
