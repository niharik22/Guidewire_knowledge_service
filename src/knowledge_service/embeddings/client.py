from typing import Protocol


class EmbeddingClient(Protocol):
    """Swappable embedding provider. Concrete adapters (OpenAI, OpenRouter, ...) implement this;
    ingestion and retrieval code depend only on this Protocol, never on a specific provider."""

    max_input_bytes: int | None

    async def embed(self, texts: list[str]) -> list[list[float]]: ...
