import hashlib
from decimal import Decimal

from .client import EmbeddingResult, EmbeddingUsage


class FakeEmbeddingClient:
    """Deterministic EmbeddingClient for tests: the same text always maps to the same vector,
    with no network call. Not a real similarity model — only useful for exercising ranking logic."""

    max_input_bytes: int | None = None
    max_inputs_per_request = 128
    _provider = "fake"
    _model = "deterministic-fake-v1"

    def __init__(self, dimensions: int = 16) -> None:
        self._dimensions = dimensions

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def model(self) -> str:
        return self._model

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return (await self.embed_with_usage(texts)).embeddings

    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult:
        return EmbeddingResult(
            embeddings=[self._vector_for(text) for text in texts],
            usage=EmbeddingUsage(
                provider=self.provider,
                model=self.model,
                input_count=len(texts),
                # UTF-8 byte length is intentionally a conservative estimate for the fake.
                input_tokens=sum(len(text.encode("utf-8")) for text in texts),
                billed_cost_usd=Decimal("0"),
            ),
        )

    def _vector_for(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [digest[i % len(digest)] / 255.0 for i in range(self._dimensions)]
