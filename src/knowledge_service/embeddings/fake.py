import hashlib


class FakeEmbeddingClient:
    """Deterministic EmbeddingClient for tests: the same text always maps to the same vector,
    with no network call. Not a real similarity model — only useful for exercising ranking logic."""

    max_input_bytes: int | None = None

    def __init__(self, dimensions: int = 16) -> None:
        self._dimensions = dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector_for(text) for text in texts]

    def _vector_for(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        return [digest[i % len(digest)] / 255.0 for i in range(self._dimensions)]
