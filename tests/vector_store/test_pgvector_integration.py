import os

import pytest
from sqlalchemy import text

from knowledge_service.db import create_engine
from knowledge_service.vector_store.pgvector import PgvectorStore
from knowledge_service.vector_store.store import VectorRecord

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_PGVECTOR_INTEGRATION") != "1",
    reason="requires the local Docker Postgres service",
)


async def test_deleting_stale_chunks_is_scoped_to_one_document() -> None:
    engine = create_engine("postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge")
    store = PgvectorStore(engine, dimensions=1, table_name="ticket10_vector_store_integration")
    await store.ensure_schema()
    try:
        await store.upsert(
            [
                _record("doc-one-current", "doc-one", "current"),
                _record("doc-one-stale", "doc-one", "stale"),
                _record("doc-two-current", "doc-two", "other document"),
            ]
        )

        await store.delete_stale_document_chunks("doc-one", {"doc-one-current"})

        assert [record.chunk_id for record in await store.document_records("doc-one")] == [
            "doc-one-current"
        ]
        assert [record.chunk_id for record in await store.document_records("doc-two")] == [
            "doc-two-current"
        ]
    finally:
        async with engine.begin() as connection:
            await connection.execute(text("DROP TABLE IF EXISTS ticket10_vector_store_integration"))
        await engine.dispose()


def _record(chunk_id: str, document_id: str, text: str) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        title="Test document",
        product="TestProduct",
        document_type="TestType",
        version="unknown",
        section="Test section",
        page=1,
        source_path="/test/document.md",
        checksum="test-checksum",
        extraction_method="text",
        text=text,
        embedding=[1.0],
    )
