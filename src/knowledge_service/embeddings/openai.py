from openai import AsyncOpenAI

from .client import EmbeddingResult, EmbeddingUsage


class OpenAIEmbeddingClient:
    """EmbeddingClient adapter backed by the OpenAI embeddings API."""

    max_input_bytes: int | None = None
    # Keep batching conservative across OpenAI-compatible providers; the auditor owns the split.
    max_inputs_per_request = 128
    _provider = "openai"

    def __init__(self, api_key: str, model: str = "text-embedding-3-small") -> None:
        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return (await self.embed_with_usage(texts)).embeddings

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return self._provider

    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult:
        response = await self._client.embeddings.create(model=self._model, input=texts)
        input_tokens = response.usage.prompt_tokens if response.usage is not None else None
        return EmbeddingResult(
            embeddings=[item.embedding for item in response.data],
            usage=EmbeddingUsage(
                provider=self.provider,
                model=self._model,
                input_count=len(texts),
                input_tokens=input_tokens,
                billed_cost_usd=None,
            ),
        )
