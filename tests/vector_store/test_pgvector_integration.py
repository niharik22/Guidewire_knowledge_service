import os

import pytest
from sqlalchemy import text

from knowledge_service.db import create_engine
from knowledge_service.ingestion.identity import chunk_id_for, document_id_for
from knowledge_service.retrieval.hybrid import HybridRetriever
from knowledge_service.vector_store.pgvector import PgvectorStore
from knowledge_service.vector_store.store import VectorRecord

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_PGVECTOR_INTEGRATION") != "1",
    reason="requires the local Docker Postgres service",
)


class FixedEmbeddingClient:
    max_input_bytes: int | None = None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]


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


async def test_lexical_query_uses_a_gin_backed_text_representation_and_filters_metadata() -> None:
    engine = create_engine("postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge")
    table_name = "ticket7_vector_store_integration"
    store = PgvectorStore(engine, dimensions=1, table_name=table_name)
    await store.ensure_schema()
    try:
        await store.upsert(
            [
                VectorRecord(
                    **{
                        **_record(
                            "policy", "policy-document", "Run genExternalSchemas to build schemas."
                        ).model_dump(),
                        "product": "PolicyCenter",
                    }
                ),
                VectorRecord(
                    **{
                        **_record(
                            "claim", "claim-document", "Run genExternalSchemas to build schemas."
                        ).model_dump(),
                        "product": "ClaimCenter",
                    }
                ),
            ]
        )

        matches = await store.lexical_query(
            "genExternalSchemas", filters={"product": "PolicyCenter"}, max_results=8
        )
        async with engine.connect() as connection:
            index_result = await connection.execute(
                text(
                    "SELECT indexdef FROM pg_indexes "
                    "WHERE tablename = 'ticket7_vector_store_integration' "
                    "AND indexdef LIKE '%USING gin%'"
                )
            )

        assert [match.record.chunk_id for match in matches] == ["policy"]
        assert index_result.scalar_one_or_none() is not None
    finally:
        async with engine.begin() as connection:
            await connection.execute(text("DROP TABLE IF EXISTS ticket7_vector_store_integration"))
        await engine.dispose()


async def test_hybrid_retrieval_merges_postgres_lexical_and_semantic_candidates() -> None:
    engine = create_engine("postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge")
    table_name = "ticket7_hybrid_integration"
    store = PgvectorStore(engine, dimensions=2, table_name=table_name)
    await store.ensure_schema()
    try:
        await store.upsert(
            [
                VectorRecord(
                    **{
                        **_record("semantic-only", "semantic", "General configuration guidance.").model_dump(),
                        "embedding": [1.0, 0.0],
                    }
                ),
                VectorRecord(
                    **{
                        **_record(
                            "both", "both", "Use genExternalSchemas for externalized schemas."
                        ).model_dump(),
                        "embedding": [0.9, 0.1],
                    }
                ),
                VectorRecord(
                    **{
                        **_record(
                            "lexical-only", "lexical", "genExternalSchemas command reference."
                        ).model_dump(),
                        "embedding": [0.0, 1.0],
                    }
                ),
            ]
        )
        retriever = HybridRetriever(FixedEmbeddingClient(), store, store)

        matches = await retriever.retrieve("genExternalSchemas", max_results=2)

        assert [match.record.chunk_id for match in matches] == ["both", "semantic-only"]
    finally:
        async with engine.begin() as connection:
            await connection.execute(text("DROP TABLE IF EXISTS ticket7_hybrid_integration"))
        await engine.dispose()


async def test_ensure_schema_upgrades_an_existing_vector_table_for_lexical_search() -> None:
    engine = create_engine("postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge")
    table_name = "ticket7_existing_vector_table"
    try:
        async with engine.begin() as connection:
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await connection.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS knowledge_service_schema_migrations "
                    "(migration_key varchar PRIMARY KEY)"
                )
            )
            await connection.execute(
                text(
                    "CREATE TABLE ticket7_existing_vector_table ("
                    "chunk_id varchar PRIMARY KEY, document_id varchar NOT NULL, title varchar NOT NULL, "
                    "product varchar NOT NULL, document_type varchar NOT NULL, version varchar NOT NULL, "
                    "section varchar NOT NULL, page integer NOT NULL, source_path varchar NOT NULL, "
                    "checksum varchar NOT NULL, extraction_method varchar NOT NULL, text text NOT NULL, "
                    "embedding vector(1) NOT NULL)"
                )
            )

        store = PgvectorStore(engine, dimensions=1, table_name=table_name)
        await store.ensure_schema()
        await store.upsert(
            [
                VectorRecord(
                    **{
                        **_record(
                            "legacy", "legacy-document", "Run genExternalSchemas for schema output."
                        ).model_dump(),
                        "product": "PolicyCenter",
                        "chunk_index": 2,
                    }
                )
            ]
        )

        matches = await store.lexical_query("genExternalSchemas", max_results=8)
        async with engine.connect() as connection:
            search_column = await connection.scalar(
                text(
                    "SELECT is_generated FROM information_schema.columns "
                    "WHERE table_name = 'ticket7_existing_vector_table' "
                    "AND column_name = 'search_vector'"
                )
            )
            source_order_column = await connection.scalar(
                text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_name = 'ticket7_existing_vector_table' "
                    "AND column_name = 'chunk_index'"
                )
            )

        assert search_column == "ALWAYS"
        assert source_order_column == "integer"
        assert [match.record.chunk_id for match in matches] == ["legacy"]
        assert (await store.document_records("legacy-document"))[0].chunk_index == 2
    finally:
        async with engine.begin() as connection:
            await connection.execute(text("DROP TABLE IF EXISTS ticket7_existing_vector_table"))
        await engine.dispose()


async def test_ensure_schema_migrates_legacy_absolute_document_identities_without_reembedding() -> None:
    engine = create_engine("postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge")
    table_name = "ticket11_portable_identity_migration"
    migration_key = f"{table_name}:portable-document-identities-v1"
    try:
        async with engine.begin() as connection:
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await connection.execute(
                text(
                    "DELETE FROM knowledge_service_schema_migrations "
                    "WHERE migration_key = :migration_key"
                ),
                {"migration_key": migration_key},
            )
            await connection.execute(text("DROP TABLE IF EXISTS ticket11_portable_identity_migration"))
            await connection.execute(
                text(
                    "CREATE TABLE ticket11_portable_identity_migration ("
                    "chunk_id varchar PRIMARY KEY, document_id varchar NOT NULL, title varchar NOT NULL, "
                    "product varchar NOT NULL, document_type varchar NOT NULL, version varchar NOT NULL, "
                    "section varchar NOT NULL, page integer NOT NULL, source_path varchar NOT NULL, "
                    "checksum varchar NOT NULL, extraction_method varchar NOT NULL, text text NOT NULL, "
                    "chunk_index integer, embedding vector(1) NOT NULL)"
                )
            )
            await connection.execute(
                text(
                    "INSERT INTO ticket11_portable_identity_migration "
                    "(chunk_id, document_id, title, product, document_type, version, section, page, "
                    "source_path, checksum, extraction_method, text, chunk_index, embedding) VALUES "
                    "('legacy-zero', 'legacy-document', 'Guide', 'PolicyCenter', 'Config', 'unknown', "
                    "'Intro', 1, '/archive/GuidewireCloudDocs/PolicyCenter/Config/guide.md', "
                    "'checksum', 'text', 'first', 0, '[1]'), "
                    "('legacy-one', 'legacy-document', 'Guide', 'PolicyCenter', 'Config', 'unknown', "
                    "'Intro', 1, '/archive/GuidewireCloudDocs/PolicyCenter/Config/guide.md', "
                    "'checksum', 'text', 'second', 1, '[1]')"
                )
            )

        store = PgvectorStore(engine, dimensions=1, table_name=table_name)
        await store.ensure_schema()

        logical_path = "PolicyCenter/Config/guide.md"
        document_id = document_id_for(logical_path)
        records = await store.document_records(document_id)

        assert [record.chunk_id for record in records] == [
            chunk_id_for(document_id, 1, 0),
            chunk_id_for(document_id, 1, 1),
        ]
        assert {record.source_path for record in records} == {logical_path}
        assert await store.document_records("legacy-document") == []
        assert [record.embedding for record in records] == [[1.0], [1.0]]
    finally:
        async with engine.begin() as connection:
            await connection.execute(
                text("DROP TABLE IF EXISTS ticket11_portable_identity_migration")
            )
            await connection.execute(
                text(
                    "DELETE FROM knowledge_service_schema_migrations "
                    "WHERE migration_key = :migration_key"
                ),
                {"migration_key": migration_key},
            )
        await engine.dispose()


async def test_ensure_schema_keeps_portable_migration_pending_without_source_order() -> None:
    engine = create_engine("postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge")
    table_name = "ticket11_portable_identity_missing_source_order"
    migration_key = f"{table_name}:portable-document-identities-v1"
    try:
        async with engine.begin() as connection:
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await connection.execute(
                text(
                    "CREATE TABLE IF NOT EXISTS knowledge_service_schema_migrations "
                    "(migration_key varchar PRIMARY KEY)"
                )
            )
            await connection.execute(
                text(
                    "DELETE FROM knowledge_service_schema_migrations "
                    "WHERE migration_key = :migration_key"
                ),
                {"migration_key": migration_key},
            )
            await connection.execute(
                text("DROP TABLE IF EXISTS ticket11_portable_identity_missing_source_order")
            )
            await connection.execute(
                text(
                    "CREATE TABLE ticket11_portable_identity_missing_source_order ("
                    "chunk_id varchar PRIMARY KEY, document_id varchar NOT NULL, title varchar NOT NULL, "
                    "product varchar NOT NULL, document_type varchar NOT NULL, version varchar NOT NULL, "
                    "section varchar NOT NULL, page integer NOT NULL, source_path varchar NOT NULL, "
                    "checksum varchar NOT NULL, extraction_method varchar NOT NULL, text text NOT NULL, "
                    "chunk_index integer, embedding vector(1) NOT NULL)"
                )
            )
            await connection.execute(
                text(
                    "INSERT INTO ticket11_portable_identity_missing_source_order "
                    "(chunk_id, document_id, title, product, document_type, version, section, page, "
                    "source_path, checksum, extraction_method, text, chunk_index, embedding) VALUES "
                    "('legacy-no-order', 'legacy-document', 'Guide', 'PolicyCenter', 'Config', "
                    "'unknown', 'Intro', 1, '/archive/GuidewireCloudDocs/PolicyCenter/Config/guide.md', "
                    "'checksum', 'text', 'first', NULL, '[1]'), "
                    "('legacy-with-order', 'legacy-document', 'Guide', 'PolicyCenter', 'Config', "
                    "'unknown', 'Intro', 1, '/archive/GuidewireCloudDocs/PolicyCenter/Config/guide.md', "
                    "'checksum', 'text', 'second', 1, '[1]')"
                )
            )

        store = PgvectorStore(engine, dimensions=1, table_name=table_name)
        with pytest.raises(RuntimeError, match="no chunk_index"):
            await store.ensure_schema()

        async with engine.connect() as connection:
            migration_exists = await connection.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM knowledge_service_schema_migrations "
                    "WHERE migration_key = :migration_key)"
                ),
                {"migration_key": migration_key},
            )
            legacy_chunks = (
                await connection.scalars(
                    text(
                        "SELECT chunk_id FROM ticket11_portable_identity_missing_source_order "
                        "ORDER BY chunk_id"
                    )
                )
            ).all()

        assert migration_exists is False
        assert legacy_chunks == ["legacy-no-order", "legacy-with-order"]
    finally:
        async with engine.begin() as connection:
            await connection.execute(
                text("DROP TABLE IF EXISTS ticket11_portable_identity_missing_source_order")
            )
            await connection.execute(
                text(
                    "DELETE FROM knowledge_service_schema_migrations "
                    "WHERE migration_key = :migration_key"
                ),
                {"migration_key": migration_key},
            )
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
