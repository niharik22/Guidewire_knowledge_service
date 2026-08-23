from types import SimpleNamespace

from knowledge_service.llm.client import Message
from knowledge_service.llm.openai import OpenAILLMClient


async def test_generate_sends_messages_and_max_tokens_and_returns_content() -> None:
    captured: dict[str, object] = {}

    async def create(**kwargs: object) -> SimpleNamespace:
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Set the flag [c1]."))],
            model="provider-model",
            usage=SimpleNamespace(prompt_tokens=12, completion_tokens=8),
        )

    client = OpenAILLMClient("test-key", "test-model")
    client._client = SimpleNamespace(  # type: ignore[assignment]
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )

    response = await client.generate(
        messages=[Message(role="user", content="How do I enable it?")], max_tokens=256
    )

    assert response.content == "Set the flag [c1]."
    assert captured["model"] == "test-model"
    assert captured["max_tokens"] == 256
    assert response.usage is not None
    assert response.usage.model == "provider-model"
    assert response.usage.prompt_tokens == 12
    assert response.usage.completion_tokens == 8
