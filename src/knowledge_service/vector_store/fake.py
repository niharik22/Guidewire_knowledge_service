import math
import re

from .store import VectorMatch, VectorRecord


class InMemoryVectorStore:
    """In-memory VectorStore for isolated unit tests of retrieval logic: no real database
    involved. Upserts by chunk_id and ranks queries by cosine similarity."""

    def __init__(self) -> None:
        self._records: dict[str, VectorRecord] = {}

    async def upsert(self, records: list[VectorRecord]) -> None:
        for record in records:
            self._records[record.chunk_id] = record

    async def document_records(self, document_id: str) -> list[VectorRecord]:
        return [record for record in self._records.values() if record.document_id == document_id]

    async def delete_stale_document_chunks(
        self, document_id: str, current_chunk_ids: set[str]
    ) -> None:
        stale_chunk_ids = [
            chunk_id
            for chunk_id, record in self._records.items()
            if record.document_id == document_id and chunk_id not in current_chunk_ids
        ]
        for chunk_id in stale_chunk_ids:
            del self._records[chunk_id]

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
        scored.sort(key=lambda match: (-match.score, match.record.chunk_id))
        return scored[:max_results]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class InMemoryLexicalSearchStore:
    """Deterministic LexicalSearchStore fake for isolated hybrid-retrieval tests."""

    def __init__(self) -> None:
        self._records: dict[str, VectorRecord] = {}

    async def upsert(self, records: list[VectorRecord]) -> None:
        for record in records:
            self._records[record.chunk_id] = record

    async def lexical_query(
        self,
        query: str,
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]:
        query_terms = set(_terms(query))
        filters = filters or {}
        matches = [
            VectorMatch(record=record, score=float(len(query_terms & set(_terms(record.text)))))
            for record in self._records.values()
            if all(getattr(record, key) == value for key, value in filters.items())
            and query_terms & set(_terms(record.text))
        ]
        matches.sort(key=lambda match: (-match.score, match.record.chunk_id))
        return matches[:max_results]


def _terms(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())
