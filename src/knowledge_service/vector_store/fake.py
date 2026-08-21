import math

from .store import VectorMatch, VectorRecord


class InMemoryVectorStore:
    """In-memory VectorStore for isolated unit tests of retrieval logic: no real database
    involved. Upserts by chunk_id and ranks queries by cosine similarity."""

    def __init__(self) -> None:
        self._records: dict[str, VectorRecord] = {}

    async def upsert(self, records: list[VectorRecord]) -> None:
        for record in records:
            self._records[record.chunk_id] = record

    async def query(
        self,
        embedding: list[float],
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]:
        filters = filters or {}
        candidates = [
            record
            for record in self._records.values()
            if all(getattr(record, key) == value for key, value in filters.items())
        ]
        scored = [
            VectorMatch(record=record, score=_cosine_similarity(embedding, record.embedding))
            for record in candidates
        ]
        scored.sort(key=lambda match: match.score, reverse=True)
        return scored[:max_results]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
