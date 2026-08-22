from ..config.settings import Settings
from .client import UsageReportingEmbeddingClient
from .fake import FakeEmbeddingClient
from .openai import OpenAIEmbeddingClient
from .openrouter import OpenRouterEmbeddingClient

# Known output sizes for OpenAI embedding models, used to catch a mismatched
# EMBEDDING_DIMENSIONS setting before it silently corrupts the pgvector column.
_OPENAI_MODEL_DIMENSIONS = {
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-ada-002": 1536,
}

# Known output sizes let us reject a bad pgvector schema configuration before ingestion.
# OpenRouter accepts a dynamic model catalog, so unknown models are checked against the
# dimensions returned by the API in OpenRouterEmbeddingClient.
_OPENROUTER_MODEL_DIMENSIONS = {
    "liquid/lfm-2.5-embedding-350m:free": 1024,
}


def build_embedding_client(settings: Settings) -> UsageReportingEmbeddingClient:
    if settings.embedding_provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("OPENAI_API_KEY is required when EMBEDDING_PROVIDER=openai")
        expected_dimensions = _OPENAI_MODEL_DIMENSIONS.get(settings.openai_embedding_model)
        if expected_dimensions and settings.embedding_dimensions != expected_dimensions:
            raise RuntimeError(
                f"EMBEDDING_DIMENSIONS={settings.embedding_dimensions} does not match "
                f"{settings.openai_embedding_model}'s output size ({expected_dimensions}); "
                "set EMBEDDING_DIMENSIONS accordingly before the pgvector column is created."
            )
        return OpenAIEmbeddingClient(settings.openai_api_key, settings.openai_embedding_model)
    if settings.embedding_provider == "openrouter":
        if not settings.openrouter_api_key:
            raise RuntimeError(
                "OPENROUTER_API_KEY is required when EMBEDDING_PROVIDER=openrouter"
            )
        expected_dimensions = _OPENROUTER_MODEL_DIMENSIONS.get(
            settings.openrouter_embedding_model
        )
        if expected_dimensions and settings.embedding_dimensions != expected_dimensions:
            raise RuntimeError(
                f"EMBEDDING_DIMENSIONS={settings.embedding_dimensions} does not match "
                f"{settings.openrouter_embedding_model}'s output size ({expected_dimensions}); "
                "set EMBEDDING_DIMENSIONS accordingly before the pgvector column is created."
            )
        return OpenRouterEmbeddingClient(
            settings.openrouter_api_key,
            settings.openrouter_embedding_model,
            settings.embedding_dimensions,
        )
    return FakeEmbeddingClient(dimensions=settings.embedding_dimensions)
