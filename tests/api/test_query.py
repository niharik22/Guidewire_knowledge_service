from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from knowledge_service.ingestion.pipeline import ingest_pdf
from knowledge_service.main import create_app

FIXTURE = str(Path(__file__).parent.parent / "fixtures" / "sample.pdf")


async def _seeded_client(canonical_root: Path) -> AsyncClient:
    # A real asyncpg connection pool is bound to the event loop it was created in, so setup
    # (ensure_schema/ingest) and requests must share one loop: httpx's ASGI transport runs the
    # app in-process on the test's own loop, unlike TestClient's separate portal thread.
    app = create_app()
    await app.state.vector_store.ensure_schema()
    # This is a real, shared dev Postgres — clear it so ranking assertions aren't polluted by
    # whatever else has been ingested into it outside this test run.
    async with app.state.engine.begin() as conn:
        await conn.execute(text("DELETE FROM knowledge_chunks"))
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

    assert body["answer"] is None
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
