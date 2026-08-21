import hashlib
import re
from dataclasses import dataclass

from ..config.settings import Settings

_TABLE_IDENTIFIER_LIMIT = 63


@dataclass(frozen=True)
class EmbeddingSpace:
    """The immutable identity of vectors that may be compared with one another."""

    provider: str
    model: str
    dimensions: int

    @property
    def table_name(self) -> str:
        provider = _identifier_part(self.provider, fallback="provider")[:10]
        model = _identifier_part(self.model.rsplit("/", maxsplit=1)[-1], fallback="model")[:15]
        fingerprint = hashlib.sha256(
            f"{self.provider}:{self.model}:{self.dimensions}".encode()
        ).hexdigest()[:10]
        table_name = f"knowledge_vectors_{provider}_{model}_{self.dimensions}_{fingerprint}"
        return table_name[:_TABLE_IDENTIFIER_LIMIT]


def _identifier_part(value: str, *, fallback: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return normalized or fallback


def active_embedding_space(settings: Settings) -> EmbeddingSpace:
    if settings.embedding_provider == "openrouter":
        model = settings.openrouter_embedding_model
    elif settings.embedding_provider == "openai":
        model = settings.openai_embedding_model
    else:
        model = "deterministic-fake"
    return EmbeddingSpace(
        provider=settings.embedding_provider,
        model=model,
        dimensions=settings.embedding_dimensions,
    )
