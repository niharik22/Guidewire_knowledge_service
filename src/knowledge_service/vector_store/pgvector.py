import hashlib
import re
from typing import cast

from pgvector.sqlalchemy import Vector
import structlog
from sqlalchemy import (
    Column,
    Computed,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    bindparam,
    delete,
    func,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import TSVECTOR, insert as pg_insert
from sqlalchemy.engine import RowMapping
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from ..ingestion.identity import chunk_id_for, document_id_for, logical_path_from_legacy_source_path
from .store import VectorMatch, VectorRecord

_UPSERT_BATCH_SIZE = 1000
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MIGRATIONS_TABLE = "knowledge_service_schema_migrations"
_PORTABLE_IDENTITY_MIGRATION = "portable-document-identities-v1"

logger = structlog.get_logger(__name__)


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
        Column("chunk_index", Integer, nullable=True),
        Column(
            "search_vector",
            TSVECTOR,
            Computed("to_tsvector('english', coalesce(text, ''))", persisted=True),
        ),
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
        table_name = _safe_identifier(self._table.name)
        index_name = _full_text_index_name(table_name)
        async with self._engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(self._metadata.create_all)
            await conn.execute(
                text(
                    f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS search_vector tsvector "
                    "GENERATED ALWAYS AS (to_tsvector('english', coalesce(text, ''))) STORED"
                )
            )
            await conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS chunk_index integer"))
            await conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS {index_name} ON {table_name} "
                    "USING gin (search_vector)"
                )
            )
            await conn.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {_MIGRATIONS_TABLE} "
                    "(migration_key varchar PRIMARY KEY)"
                )
            )
            await self._migrate_legacy_document_identities(conn)

    async def upsert(self, records: list[VectorRecord]) -> None:
        if not records:
            return
        async with self._engine.begin() as conn:
            for batch in _record_batches(records):
                rows = [record.model_dump() for record in batch]
                insert_stmt = pg_insert(self._table).values(rows)
                update_columns = {
                    name: insert_stmt.excluded[name]
                    for name in VectorRecord.model_fields
                    if name != "chunk_id"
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
        stmt = select(self._table, distance.label("distance")).order_by(
            distance, self._table.c.chunk_id
        ).limit(max_results)
        for key, value in (filters or {}).items():
            stmt = stmt.where(self._table.c[key] == value)

        async with self._engine.connect() as conn:
            result = await conn.execute(stmt)
            rows = result.mappings().all()

        return [
            VectorMatch(record=_vector_record_from_row(row), score=1.0 - float(row["distance"]))
            for row in rows
        ]

    async def lexical_query(
        self,
        query: str,
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]:
        search_query = func.websearch_to_tsquery("english", query)
        rank = func.ts_rank_cd(self._table.c.search_vector, search_query)
        stmt = (
            select(self._table, rank.label("rank"))
            .where(self._table.c.search_vector.op("@@")(search_query))
            .order_by(rank.desc(), self._table.c.chunk_id)
            .limit(max_results)
        )
        for key, value in (filters or {}).items():
            stmt = stmt.where(self._table.c[key] == value)

        async with self._engine.connect() as conn:
            rows = (await conn.execute(stmt)).mappings().all()

        return [
            VectorMatch(record=_vector_record_from_row(row), score=float(row["rank"])) for row in rows
        ]

    async def _migrate_legacy_document_identities(self, conn: AsyncConnection) -> None:
        """Make existing absolute-path identities portable without re-embedding their vectors."""
        migration_key = f"{self._table.name}:{_PORTABLE_IDENTITY_MIGRATION}"
        already_migrated = await conn.scalar(
            text(
                f"SELECT EXISTS (SELECT 1 FROM {_MIGRATIONS_TABLE} "
                "WHERE migration_key = :migration_key)"
            ),
            {"migration_key": migration_key},
        )
        if already_migrated:
            return

        rows = (
            await conn.execute(
                select(
                    self._table.c.chunk_id,
                    self._table.c.product,
                    self._table.c.source_path,
                    self._table.c.page,
                    self._table.c.chunk_index,
                )
            )
        ).mappings()
        updates: list[dict[str, str]] = []
        skipped_without_chunk_index = 0
        for row in rows:
            logical_path = logical_path_from_legacy_source_path(
                cast(str, row["product"]), cast(str, row["source_path"])
            )
            chunk_index = cast(int | None, row["chunk_index"])
            if logical_path is None or logical_path == row["source_path"]:
                continue
            if chunk_index is None:
                skipped_without_chunk_index += 1
                continue
            document_id = document_id_for(logical_path)
            updates.append(
                {
                    "old_chunk_id": cast(str, row["chunk_id"]),
                    "new_chunk_id": chunk_id_for(
                        document_id, cast(int, row["page"]), chunk_index
                    ),
                    "new_document_id": document_id,
                    "new_source_path": logical_path,
                }
            )

        if updates:
            statement = (
                update(self._table)
                .where(self._table.c.chunk_id == bindparam("old_chunk_id"))
                .values(
                    chunk_id=bindparam("new_chunk_id"),
                    document_id=bindparam("new_document_id"),
                    source_path=bindparam("new_source_path"),
                )
            )
            for batch in _dictionary_batches(updates):
                await conn.execute(statement, batch)
        if skipped_without_chunk_index:
            logger.error(
                "portable_document_identity_migration_blocked",
                table_name=self._table.name,
                chunks_migrated=len(updates),
                chunks_missing_source_order=skipped_without_chunk_index,
            )
            raise RuntimeError(
                "Cannot migrate legacy vector identities because "
                f"{skipped_without_chunk_index} chunk(s) have no chunk_index. "
                "Backfill their source order or re-ingest the affected corpus before retrying."
            )
        await conn.execute(
            text(f"INSERT INTO {_MIGRATIONS_TABLE} (migration_key) VALUES (:migration_key)"),
            {"migration_key": migration_key},
        )
        logger.info(
            "portable_document_identity_migration_completed",
            table_name=self._table.name,
            chunks_migrated=len(updates),
            chunks_skipped_without_source_order=skipped_without_chunk_index,
        )


def _vector_record_from_row(row: RowMapping) -> VectorRecord:
    fields = {name: row[name] for name in VectorRecord.model_fields}
    fields["embedding"] = list(cast(list[float], fields["embedding"]))
    return VectorRecord.model_validate(fields)


def _record_batches(records: list[VectorRecord]) -> list[list[VectorRecord]]:
    return [
        records[start : start + _UPSERT_BATCH_SIZE]
        for start in range(0, len(records), _UPSERT_BATCH_SIZE)
    ]


def _dictionary_batches(rows: list[dict[str, str]]) -> list[list[dict[str, str]]]:
    return [
        rows[start : start + _UPSERT_BATCH_SIZE] for start in range(0, len(rows), _UPSERT_BATCH_SIZE)
    ]


def _safe_identifier(identifier: str) -> str:
    if not _IDENTIFIER.fullmatch(identifier):
        raise ValueError(f"Unsafe PostgreSQL identifier: {identifier!r}")
    return identifier


def _full_text_index_name(table_name: str) -> str:
    digest = hashlib.sha256(table_name.encode("utf-8")).hexdigest()[:12]
    return f"knowledge_fts_{digest}"
