from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class EmbeddingUsage:
    """Provider-neutral metadata from exactly one embedding provider request."""

    provider: str
    model: str
    input_count: int
    input_tokens: int | None
    billed_cost_usd: Decimal | None


@dataclass(frozen=True)
class EmbeddingResult:
    """Embedding vectors and the provider's usage metadata, if it reported any."""

    embeddings: list[list[float]]
    usage: EmbeddingUsage | None


class EmbeddingClient(Protocol):
    """Swappable embedding provider. Concrete adapters (OpenAI, OpenRouter, ...) implement this;
    ingestion and retrieval code depend only on this Protocol, never on a specific provider."""

    max_input_bytes: int | None

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class UsageReportingEmbeddingClient(Protocol):
    """A provider adapter that reports one real provider request at a time."""

    max_input_bytes: int | None
    max_inputs_per_request: int

    @property
    def provider(self) -> str: ...

    @property
    def model(self) -> str: ...

    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult: ...
