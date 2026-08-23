import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any

from openai import AsyncOpenAI, RateLimitError
from openai.types import CreateEmbeddingResponse

from .client import EmbeddingResult, EmbeddingUsage

_MAX_INPUTS_PER_REQUEST = 128
_MAX_RATE_LIMIT_RETRIES = 6
_INITIAL_RETRY_DELAY_SECONDS = 2.0
# LFM's maximum is 512 tokens. UTF-8 bytes are a conservative tokenizer-independent
# upper bound, keeping even dense schema/code text under that model limit. An unknown
# OpenRouter model does not inherit this limit: operators may supply QUERY_MAX_INPUT_BYTES
# until its documented input limit is added here.
_MODEL_MAX_INPUT_BYTES = {
    "liquid/lfm-2.5-embedding-350m:free": 400,
}


class OpenRouterEmbeddingClient:
    """EmbeddingClient adapter for OpenRouter's OpenAI-compatible embeddings API."""

    max_input_bytes: int | None
    max_inputs_per_request = _MAX_INPUTS_PER_REQUEST
    _provider = "openrouter"

    def __init__(self, api_key: str, model: str, dimensions: int) -> None:
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            max_retries=0,
        )
        self._model = model
        self._dimensions = dimensions
        self.max_input_bytes = _MODEL_MAX_INPUT_BYTES.get(model)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), _MAX_INPUTS_PER_REQUEST):
            batch = texts[start : start + _MAX_INPUTS_PER_REQUEST]
            response = await self._embed_batch(batch)
            embeddings.extend(item.embedding for item in sorted(response.data, key=lambda item: item.index))
        self._validate_dimensions(embeddings)
        return embeddings

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return self._provider

    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult:
        # The auditing adapter owns retries so it can record every network attempt separately.
        response = await self._embed_once(texts)
        embeddings = [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
        self._validate_dimensions(embeddings)
        return EmbeddingResult(
            embeddings=embeddings,
            usage=EmbeddingUsage(
                provider=self.provider,
                model=self._model,
                input_count=len(texts),
                input_tokens=_reported_input_tokens(response),
                billed_cost_usd=_reported_billed_cost(response),
            ),
        )

    def _validate_dimensions(self, embeddings: list[list[float]]) -> None:
        actual_dimensions = {len(embedding) for embedding in embeddings}
        if embeddings and actual_dimensions != {self._dimensions}:
            raise RuntimeError(
                f"OpenRouter model {self._model!r} returned {sorted(actual_dimensions)} dimensions; "
                f"EMBEDDING_DIMENSIONS is configured as {self._dimensions}. "
                "Use the model's output dimension before creating the pgvector schema."
            )

    async def _embed_batch(self, texts: list[str]) -> CreateEmbeddingResponse:
        for attempt in range(_MAX_RATE_LIMIT_RETRIES + 1):
            try:
                return await self._embed_once(texts)
            except RateLimitError as error:
                if attempt == _MAX_RATE_LIMIT_RETRIES:
                    raise
                await asyncio.sleep(_rate_limit_delay_seconds(error, attempt))
        raise AssertionError("unreachable")

    async def _embed_once(self, texts: list[str]) -> CreateEmbeddingResponse:
        return await self._client.embeddings.create(model=self._model, input=texts)


def _rate_limit_delay_seconds(error: RateLimitError, attempt: int) -> float:
    retry_after = error.response.headers.get("retry-after")
    if retry_after is not None:
        try:
            return max(0.0, float(str(retry_after)))
        except ValueError:
            pass
    return _INITIAL_RETRY_DELAY_SECONDS * (2.0**attempt)


def _reported_input_tokens(response: CreateEmbeddingResponse) -> int | None:
    usage: Any = getattr(response, "usage", None)
    value: Any = getattr(usage, "prompt_tokens", None)
    return value if isinstance(value, int) else None


def _reported_billed_cost(response: CreateEmbeddingResponse) -> Decimal | None:
    usage: Any = getattr(response, "usage", None)
    for attribute in ("cost", "total_cost", "billed_cost"):
        value: Any = getattr(usage, attribute, None)
        if value is None:
            continue
        try:
            return Decimal(str(value))
        except InvalidOperation:
            continue
    return None
