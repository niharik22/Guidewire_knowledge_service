from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from knowledge_service.dependencies import (
    get_embedding_client,
    get_lexical_search_store,
    get_vector_store,
)
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.ingestion.pipeline import ingest_pdf
from knowledge_service.main import create_app
from knowledge_service.vector_store.pgvector import PgvectorStore
from knowledge_service.vector_store.store import VectorRecord

FIXTURE = str(Path(__file__).parent.parent / "fixtures" / "sample.pdf")
QUERY_TEST_TABLE = "knowledge_query_api_test"


class FixedEmbeddingClient:
    max_input_bytes: int | None = None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]


async def _seeded_client(canonical_root: Path) -> AsyncClient:
    # A real asyncpg connection pool is bound to the event loop it was created in, so setup
    # (ensure_schema/ingest) and requests must share one loop: httpx's ASGI transport runs the
    # app in-process on the test's own loop, unlike TestClient's separate portal thread.
    app = create_app()
    app.state.embedding_client = FakeEmbeddingClient()
    app.state.vector_store = PgvectorStore(
        app.state.engine, dimensions=16, table_name=QUERY_TEST_TABLE
    )
    await app.state.vector_store.ensure_schema()
    # Use a dedicated table so developer corpus data never affects these assertions.
    async with app.state.engine.begin() as conn:
        await conn.execute(text(f"DELETE FROM {QUERY_TEST_TABLE}"))
    await ingest_pdf(
        FIXTURE,
        product="PolicyCenter",
        document_type="Config",
        canonical_root=canonical_root,
        embedding_client=app.state.embedding_client,
        vector_store=app.state.vector_store,
    )
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_query_returns_a_cited_result_from_the_ingested_pdf(tmp_path: Path) -> None:
    async with await _seeded_client(tmp_path / "canonical-documents") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={"question": "How do workflows route activities in PolicyCenter?"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["question"] == "How do workflows route activities in PolicyCenter?"
    assert len(body["results"]) >= 1

    result = body["results"][0]
    assert result["document_id"]
    assert result["title"] == "Sample PolicyCenter Configuration Guide"
    assert result["product"] == "PolicyCenter"
    assert result["document_type"] == "Config"
    assert result["version"] == "unknown"
    assert result["section"]
    assert result["page"] >= 1
    assert result["chunk_id"]
    assert result["extraction_method"] == "text"
    assert result["text"]

    # include_answer defaults to true and the app's default LLM_PROVIDER is the fake adapter,
    # so a validly-cited answer is synthesized by default (ticket 12).
    assert body["answer"] is not None
    assert "[" in body["answer"]
    assert body["confidence"] in {"HIGH", "MEDIUM", "LOW"}
    assert body["warnings"] == []


async def test_query_returns_the_full_chunk_text_not_a_snippet(tmp_path: Path) -> None:
    async with await _seeded_client(tmp_path / "canonical-documents") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={"question": "Product Model configuration", "max_results": 3},
        )

    body = response.json()
    matching = [r for r in body["results"] if "Product Model" in r["text"]]
    assert matching
    assert len(matching[0]["text"]) > len("Product Model")


async def test_query_derives_ocr_warning_and_confidence_through_the_real_pgvector_store() -> None:
    app = create_app()
    table_name = "ticket9_query_confidence_integration"
    store = PgvectorStore(app.state.engine, dimensions=2, table_name=table_name)
    await store.ensure_schema()
    await store.upsert(
        [
            VectorRecord(
                chunk_id="ocr-match",
                document_id="document",
                title="OCR guide",
                product="PolicyCenter",
                document_type="Config",
                version="2026.07.0",
                section="Configuration",
                page=1,
                source_path="guide.pdf",
                checksum="checksum",
                extraction_method="ocr",
                text="OCR-extracted configuration guidance.",
                embedding=[1.0, 0.0],
                chunk_index=0,
            ),
            VectorRecord(
                chunk_id="distant-match",
                document_id="document",
                title="OCR guide",
                product="PolicyCenter",
                document_type="Config",
                version="2026.07.0",
                section="Configuration",
                page=1,
                source_path="guide.pdf",
                checksum="checksum",
                extraction_method="text",
                text="Unrelated material.",
                embedding=[0.0, 1.0],
                chunk_index=1,
            ),
        ]
    )
    app.dependency_overrides[get_embedding_client] = lambda: FixedEmbeddingClient()
    app.dependency_overrides[get_vector_store] = lambda: store
    app.dependency_overrides[get_lexical_search_store] = lambda: store

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={"question": "How is configuration set?", "max_results": 2},
            )
    finally:
        async with app.state.engine.begin() as conn:
            await conn.execute(text(f"DROP TABLE IF EXISTS {table_name}"))
        await app.state.engine.dispose()

    assert response.status_code == 200
    body = response.json()
    assert body["confidence"] == "MEDIUM"
    assert body["warnings"] == [
        "Some returned evidence was extracted with OCR and may contain recognition errors."
    ]
