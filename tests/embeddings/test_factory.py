import pytest

from knowledge_service.config.settings import Settings
from knowledge_service.embeddings.factory import build_embedding_client
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.embeddings.openai import OpenAIEmbeddingClient
from knowledge_service.embeddings.openrouter import OpenRouterEmbeddingClient


def test_build_embedding_client_defaults_to_fake() -> None:
    client = build_embedding_client(Settings())

    assert isinstance(client, FakeEmbeddingClient)


def test_build_embedding_client_builds_openai_when_configured_correctly() -> None:
    settings = Settings(
        embedding_provider="openai",
        openai_api_key="test-key",
        openai_embedding_model="text-embedding-3-small",
        embedding_dimensions=1536,
    )

    client = build_embedding_client(settings)

    assert isinstance(client, OpenAIEmbeddingClient)


def test_build_embedding_client_requires_an_api_key_for_openai() -> None:
    settings = Settings(embedding_provider="openai", openai_api_key=None)

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        build_embedding_client(settings)


def test_build_embedding_client_builds_openrouter_when_configured_correctly() -> None:
    settings = Settings(
        embedding_provider="openrouter",
        openrouter_api_key="test-key",
        openrouter_embedding_model="liquid/lfm-2.5-embedding-350m:free",
        embedding_dimensions=1024,
    )

    client = build_embedding_client(settings)

    assert isinstance(client, OpenRouterEmbeddingClient)


def test_build_embedding_client_requires_an_api_key_for_openrouter() -> None:
    settings = Settings(embedding_provider="openrouter", openrouter_api_key=None)

    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        build_embedding_client(settings)


def test_build_embedding_client_rejects_openrouter_dimension_mismatch() -> None:
    settings = Settings(
        embedding_provider="openrouter",
        openrouter_api_key="test-key",
        openrouter_embedding_model="liquid/lfm-2.5-embedding-350m:free",
        embedding_dimensions=16,
    )

    with pytest.raises(RuntimeError, match="EMBEDDING_DIMENSIONS"):
        build_embedding_client(settings)


def test_build_embedding_client_rejects_a_dimension_mismatch_for_a_known_model() -> None:
    settings = Settings(
        embedding_provider="openai",
        openai_api_key="test-key",
        openai_embedding_model="text-embedding-3-small",
        embedding_dimensions=16,  # the fake client's default, not the real model's 1536
    )

    with pytest.raises(RuntimeError, match="EMBEDDING_DIMENSIONS"):
        build_embedding_client(settings)
