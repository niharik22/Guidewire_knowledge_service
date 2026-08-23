import pytest

from knowledge_service.config.settings import Settings
from knowledge_service.llm.anthropic import AnthropicLLMClient
from knowledge_service.llm.azure import AzureOpenAILLMClient
from knowledge_service.llm.factory import build_llm_client
from knowledge_service.llm.fake import FakeLLMClient
from knowledge_service.llm.openai import OpenAILLMClient
from knowledge_service.llm.openrouter import OpenRouterLLMClient


def test_build_llm_client_defaults_to_fake() -> None:
    client = build_llm_client(Settings())

    assert isinstance(client, FakeLLMClient)


def test_build_llm_client_builds_openrouter_when_configured_correctly() -> None:
    settings = Settings(llm_provider="openrouter", openrouter_api_key="test-key")

    client = build_llm_client(settings)

    assert isinstance(client, OpenRouterLLMClient)


def test_build_llm_client_requires_an_api_key_for_openrouter() -> None:
    settings = Settings(llm_provider="openrouter", openrouter_api_key=None)

    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        build_llm_client(settings)


def test_build_llm_client_builds_openai_when_configured_correctly() -> None:
    settings = Settings(llm_provider="openai", openai_api_key="test-key")

    client = build_llm_client(settings)

    assert isinstance(client, OpenAILLMClient)


def test_build_llm_client_requires_an_api_key_for_openai() -> None:
    settings = Settings(llm_provider="openai", openai_api_key=None)

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        build_llm_client(settings)


def test_build_llm_client_builds_anthropic_when_configured_correctly() -> None:
    settings = Settings(llm_provider="anthropic", anthropic_api_key="test-key")

    client = build_llm_client(settings)

    assert isinstance(client, AnthropicLLMClient)


def test_build_llm_client_requires_an_api_key_for_anthropic() -> None:
    settings = Settings(llm_provider="anthropic", anthropic_api_key=None)

    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        build_llm_client(settings)


def test_build_llm_client_builds_azure_when_configured_correctly() -> None:
    settings = Settings(
        llm_provider="azure",
        azure_openai_api_key="test-key",
        azure_openai_endpoint="https://example.openai.azure.com",
        azure_openai_deployment="gpt-deployment",
    )

    client = build_llm_client(settings)

    assert isinstance(client, AzureOpenAILLMClient)


def test_build_llm_client_requires_full_configuration_for_azure() -> None:
    settings = Settings(llm_provider="azure", azure_openai_api_key="test-key")

    with pytest.raises(RuntimeError, match="AZURE_OPENAI"):
        build_llm_client(settings)
