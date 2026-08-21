from openai import AsyncOpenAI

_MAX_INPUTS_PER_REQUEST = 128


class OpenRouterEmbeddingClient:
    """EmbeddingClient adapter for OpenRouter's OpenAI-compatible embeddings API."""

    def __init__(self, api_key: str, model: str, dimensions: int) -> None:
        self._client = AsyncOpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")
        self._model = model
        self._dimensions = dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), _MAX_INPUTS_PER_REQUEST):
            batch = texts[start : start + _MAX_INPUTS_PER_REQUEST]
            response = await self._client.embeddings.create(model=self._model, input=batch)
            embeddings.extend(
                item.embedding for item in sorted(response.data, key=lambda item: item.index)
            )
        actual_dimensions = {len(embedding) for embedding in embeddings}
        if actual_dimensions != {self._dimensions}:
            raise RuntimeError(
                f"OpenRouter model {self._model!r} returned {sorted(actual_dimensions)} dimensions; "
                f"EMBEDDING_DIMENSIONS is configured as {self._dimensions}. "
                "Use the model's output dimension before creating the pgvector schema."
            )
        return embeddings
