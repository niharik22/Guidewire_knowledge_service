from types import SimpleNamespace

from knowledge_service.llm.azure import AzureOpenAILLMClient
from knowledge_service.llm.client import Message


async def test_generate_addresses_the_deployment_name_and_returns_content() -> None:
    captured: dict[str, object] = {}

    async def create(**kwargs: object) -> SimpleNamespace:
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Set the flag [c1]."))],
            model="provider-model",
            usage=SimpleNamespace(prompt_tokens=12, completion_tokens=8),
        )

    client = AzureOpenAILLMClient(
        "test-key", "https://example.openai.azure.com", "gpt-deployment", "2024-10-21"
    )
    client._client = SimpleNamespace(  # type: ignore[assignment]
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )

    response = await client.generate(
        messages=[Message(role="user", content="How do I enable it?")], max_tokens=256
    )

    assert response.content == "Set the flag [c1]."
    assert captured["model"] == "gpt-deployment"
    assert captured["max_tokens"] == 256
    assert response.usage is not None
    assert response.usage.model == "provider-model"
    assert response.usage.prompt_tokens == 12
    assert response.usage.completion_tokens == 8
