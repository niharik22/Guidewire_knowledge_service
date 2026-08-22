import asyncio

from openai import AsyncOpenAI, RateLimitError
from openai.types import CreateEmbeddingResponse

_MAX_INPUTS_PER_REQUEST = 128
_MAX_RATE_LIMIT_RETRIES = 6
_INITIAL_RETRY_DELAY_SECONDS = 2.0
# LFM's maximum is 512 tokens. UTF-8 bytes are a conservative tokenizer-independent
# upper bound, keeping even dense schema/code text under that model limit.
_MAX_INPUT_BYTES = 400


class OpenRouterEmbeddingClient:
    """EmbeddingClient adapter for OpenRouter's OpenAI-compatible embeddings API."""

    max_input_bytes: int | None = _MAX_INPUT_BYTES

    def __init__(self, api_key: str, model: str, dimensions: int) -> None:
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            max_retries=0,
        )
        self._model = model
        self._dimensions = dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), _MAX_INPUTS_PER_REQUEST):
            batch = texts[start : start + _MAX_INPUTS_PER_REQUEST]
            response = await self._embed_batch(batch)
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

    async def _embed_batch(self, texts: list[str]) -> CreateEmbeddingResponse:
        for attempt in range(_MAX_RATE_LIMIT_RETRIES + 1):
            try:
                return await self._client.embeddings.create(model=self._model, input=texts)
            except RateLimitError as error:
                if attempt == _MAX_RATE_LIMIT_RETRIES:
                    raise
                await asyncio.sleep(_rate_limit_delay_seconds(error, attempt))
        raise AssertionError("unreachable")


def _rate_limit_delay_seconds(error: RateLimitError, attempt: int) -> float:
    retry_after = error.response.headers.get("retry-after")
    if retry_after is not None:
        try:
            return max(0.0, float(str(retry_after)))
        except ValueError:
            pass
    return _INITIAL_RETRY_DELAY_SECONDS * (2.0**attempt)
