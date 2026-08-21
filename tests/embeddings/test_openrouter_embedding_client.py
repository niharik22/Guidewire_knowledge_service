from types import SimpleNamespace

from knowledge_service.embeddings.openrouter import OpenRouterEmbeddingClient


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
