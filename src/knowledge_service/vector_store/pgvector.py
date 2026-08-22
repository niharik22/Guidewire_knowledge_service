from typing import cast

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, Integer, MetaData, String, Table, Text, delete, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncEngine

from .store import VectorMatch, VectorRecord

_UPSERT_BATCH_SIZE = 1000


def _build_table(metadata: MetaData, dimensions: int, table_name: str) -> Table:
    return Table(
        table_name,
        metadata,
        Column("chunk_id", String, primary_key=True),
        Column("document_id", String, nullable=False),
        Column("title", String, nullable=False),
        Column("product", String, nullable=False, index=True),
        Column("document_type", String, nullable=False, index=True),
        Column("version", String, nullable=False, index=True),
        Column("section", String, nullable=False),
        Column("page", Integer, nullable=False),
        Column("source_path", String, nullable=False),
        Column("checksum", String, nullable=False),
        Column("extraction_method", String, nullable=False),
        Column("text", Text, nullable=False),
        Column("embedding", Vector(dimensions), nullable=False),
    )


class PgvectorStore:
    """VectorStore adapter backed by Postgres + pgvector."""

    def __init__(
        self, engine: AsyncEngine, dimensions: int, table_name: str = "knowledge_chunks"
    ) -> None:
        self._engine = engine
        self._metadata = MetaData()
        self._table = _build_table(self._metadata, dimensions, table_name)

    async def ensure_schema(self) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(self._metadata.create_all)

    async def upsert(self, records: list[VectorRecord]) -> None:
        if not records:
            return
        async with self._engine.begin() as conn:
            for batch in _record_batches(records):
                rows = [record.model_dump() for record in batch]
                insert_stmt = pg_insert(self._table).values(rows)
                update_columns = {
                    column.name: insert_stmt.excluded[column.name]
                    for column in self._table.columns
                    if column.name != "chunk_id"
                }
                stmt = insert_stmt.on_conflict_do_update(
                    index_elements=["chunk_id"], set_=update_columns
                )
                await conn.execute(stmt)

    async def document_records(self, document_id: str) -> list[VectorRecord]:
        stmt = select(self._table).where(self._table.c.document_id == document_id)
        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).mappings().all()
        return [_vector_record_from_row(row) for row in rows]

    async def delete_stale_document_chunks(
        self, document_id: str, current_chunk_ids: set[str]
    ) -> None:
        stmt = delete(self._table).where(self._table.c.document_id == document_id)
        if current_chunk_ids:
            stmt = stmt.where(self._table.c.chunk_id.not_in(current_chunk_ids))
        async with self._engine.begin() as conn:
            await conn.execute(stmt)

    async def query(
        self,
        embedding: list[float],
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]:
        distance = self._table.c.embedding.cosine_distance(embedding)
        stmt = select(self._table, distance.label("distance")).order_by(distance).limit(
            max_results
        )
        for key, value in (filters or {}).items():
            stmt = stmt.where(self._table.c[key] == value)

        async with self._engine.connect() as conn:
            result = await conn.execute(stmt)
            rows = result.mappings().all()

        return [
            VectorMatch(record=_vector_record_from_row(row), score=1.0 - float(row["distance"]))
            for row in rows
        ]


def _vector_record_from_row(row: RowMapping) -> VectorRecord:
    fields = {name: row[name] for name in VectorRecord.model_fields}
    fields["embedding"] = list(cast(list[float], fields["embedding"]))
    return VectorRecord.model_validate(fields)


def _record_batches(records: list[VectorRecord]) -> list[list[VectorRecord]]:
    return [
        records[start : start + _UPSERT_BATCH_SIZE]
        for start in range(0, len(records), _UPSERT_BATCH_SIZE)
    ]
