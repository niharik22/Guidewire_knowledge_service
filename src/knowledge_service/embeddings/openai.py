from openai import AsyncOpenAI


class OpenAIEmbeddingClient:
    """EmbeddingClient adapter backed by the OpenAI embeddings API."""

    max_input_bytes: int | None = None

    def __init__(self, api_key: str, model: str = "text-embedding-3-small") -> None:
        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self._client.embeddings.create(model=self._model, input=texts)
        return [item.embedding for item in response.data]
