from types import SimpleNamespace
from decimal import Decimal

import httpx2
import pytest
from openai import RateLimitError

from knowledge_service.embeddings.openrouter import OpenRouterEmbeddingClient


def test_openrouter_input_limit_is_declared_only_for_known_models() -> None:
    known = OpenRouterEmbeddingClient(
        "test-key", "liquid/lfm-2.5-embedding-350m:free", dimensions=1024
    )
    unknown = OpenRouterEmbeddingClient("test-key", "other/embedding-model", dimensions=1024)

    assert known.max_input_bytes == 400
    assert unknown.max_input_bytes is None


class LimitedEmbeddingsEndpoint:
    def __init__(self) -> None:
        self.batch_sizes: list[int] = []

    async def create(self, *, model: str, input: list[str]) -> SimpleNamespace:
        self.batch_sizes.append(len(input))
        if len(input) > 128:
            raise RuntimeError("Too big: expected array to have <=128 items")
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=index, embedding=[float(value)])
                for index, value in enumerate(input)
            ]
        )


async def test_openrouter_embeddings_are_batched_to_the_provider_limit() -> None:
    endpoint = LimitedEmbeddingsEndpoint()
    client = OpenRouterEmbeddingClient("test-key", "test-model", dimensions=1)
    client._client = SimpleNamespace(embeddings=endpoint)  # type: ignore[assignment]

    embeddings = await client.embed([str(index) for index in range(129)])

    assert endpoint.batch_sizes == [128, 1]
    assert embeddings == [[float(index)] for index in range(129)]


class RateLimitedEmbeddingsEndpoint:
    def __init__(self) -> None:
        self.calls = 0

    async def create(self, *, model: str, input: list[str]) -> SimpleNamespace:
        self.calls += 1
        if self.calls == 1:
            response = httpx2.Response(
                429,
                headers={"retry-after": "3"},
                request=httpx2.Request("POST", "https://openrouter.ai/api/v1/embeddings"),
            )
            raise RateLimitError("rate limited", response=response, body=None)
        return SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[1.0])])


async def test_openrouter_honors_retry_after_for_rate_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    endpoint = RateLimitedEmbeddingsEndpoint()
    client = OpenRouterEmbeddingClient("test-key", "test-model", dimensions=1)
    client._client = SimpleNamespace(embeddings=endpoint)  # type: ignore[assignment]
    waits: list[float] = []

    async def record_sleep(delay: float) -> None:
        waits.append(delay)

    monkeypatch.setattr("knowledge_service.embeddings.openrouter.asyncio.sleep", record_sleep)

    assert await client.embed(["text"]) == [[1.0]]
    assert endpoint.calls == 2
    assert waits == [3.0]


async def test_openrouter_exposes_reported_usage_and_optional_billed_cost() -> None:
    endpoint = SimpleNamespace(
        create=lambda **_: _response_with_usage(),
    )
    client = OpenRouterEmbeddingClient("test-key", "test-model", dimensions=1)
    client._client = SimpleNamespace(embeddings=endpoint)  # type: ignore[assignment]

    result = await client.embed_with_usage(["text"])

    assert result.embeddings == [[1.0]]
    assert result.usage is not None
    assert result.usage.input_tokens == 7
    assert result.usage.billed_cost_usd == Decimal("0.00042")


async def _response_with_usage() -> SimpleNamespace:
    return SimpleNamespace(
        data=[SimpleNamespace(index=0, embedding=[1.0])],
        usage=SimpleNamespace(prompt_tokens=7, cost="0.00042"),
    )
