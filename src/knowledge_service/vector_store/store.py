from typing import Literal, Protocol

from pydantic import BaseModel


class VectorRecord(BaseModel):
    """One chunk's full metadata (per the knowledge base's citation schema) plus its embedding."""

    chunk_id: str
    document_id: str
    title: str
    product: str
    document_type: str
    version: str
    section: str
    page: int
    source_path: str
    checksum: str
    extraction_method: Literal["text", "ocr"]
    text: str
    embedding: list[float]
    # Persisted source order within a page. Legacy rows have no value until their next
    # metadata-only re-ingestion, so callers must not infer adjacency from chunk_id.
    chunk_index: int | None = None


class VectorMatch(BaseModel):
    record: VectorRecord
    score: float


class VectorStore(Protocol):
    """Swappable vector store. The pgvector-backed adapter is the real implementation;
    retrieval and ingestion logic depend only on this Protocol."""

    async def upsert(self, records: list[VectorRecord]) -> None: ...

    async def document_records(self, document_id: str) -> list[VectorRecord]: ...

    async def delete_stale_document_chunks(
        self, document_id: str, current_chunk_ids: set[str]
    ) -> None: ...

    async def query(
        self,
        embedding: list[float],
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]: ...


class LexicalSearchStore(Protocol):
    """Swappable full-text search adapter over the same chunk citation records."""

    async def lexical_query(
        self,
        query: str,
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]: ...
