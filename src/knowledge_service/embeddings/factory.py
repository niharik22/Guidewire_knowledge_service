from ..config.settings import Settings
from .client import EmbeddingClient
from .fake import FakeEmbeddingClient
from .openai import OpenAIEmbeddingClient

# Known output sizes for OpenAI embedding models, used to catch a mismatched
# EMBEDDING_DIMENSIONS setting before it silently corrupts the pgvector column.
_OPENAI_MODEL_DIMENSIONS = {
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-ada-002": 1536,
}


def build_embedding_client(settings: Settings) -> EmbeddingClient:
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
    return FakeEmbeddingClient(dimensions=settings.embedding_dimensions)
