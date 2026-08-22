from httpx import ASGITransport, AsyncClient

from knowledge_service.dependencies import (
    get_embedding_client,
    get_lexical_search_store,
    get_vector_store,
)
from knowledge_service.main import create_app
from knowledge_service.vector_store.fake import InMemoryLexicalSearchStore, InMemoryVectorStore
from knowledge_service.vector_store.store import VectorRecord


class FixedEmbeddingClient:
    max_input_bytes: int | None = None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]


class ContextMustNotBeReadStore(InMemoryVectorStore):
    async def document_records(self, document_id: str) -> list[VectorRecord]:
        raise AssertionError("include_answer=false must not prepare synthesis context")


def _record(chunk_id: str, *, text: str, embedding: list[float]) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk_id,
        document_id=f"document-{chunk_id}",
        title="Integration guide",
        product="PolicyCenter",
        document_type="Integ",
        version="2026.07.0",
        section="Schemas",
        page=1,
        source_path="guide.md",
        checksum="checksum",
        extraction_method="text",
        text=text,
        embedding=embedding,
    )


async def test_query_promotes_an_exact_identifier_found_by_lexical_retrieval() -> None:
    semantic_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    records = [
        _record("semantic-only", text="General integration guidance.", embedding=[1.0, 0.0]),
        _record(
            "exact-identifier",
            text="Run genExternalSchemas to generate externalized schemas.",
            embedding=[0.9, 0.1],
        ),
    ]
    await semantic_store.upsert(records)
    await lexical_store.upsert(records)
    app = create_app()
    app.dependency_overrides[get_embedding_client] = lambda: FixedEmbeddingClient()
    app.dependency_overrides[get_vector_store] = lambda: semantic_store
    app.dependency_overrides[get_lexical_search_store] = lambda: lexical_store

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={
                "question": "genExternalSchemas",
                "search_mode": "hybrid",
                "max_results": 2,
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["search_mode"] == "hybrid"
    assert [result["chunk_id"] for result in body["results"]] == [
        "exact-identifier",
        "semantic-only",
    ]


async def test_query_defaults_to_semantic_search_and_reports_the_selected_mode() -> None:
    semantic_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    records = [
        _record("semantic-only", text="General integration guidance.", embedding=[1.0, 0.0]),
        _record(
            "exact-identifier",
            text="Run genExternalSchemas to generate externalized schemas.",
            embedding=[0.9, 0.1],
        ),
    ]
    await semantic_store.upsert(records)
    await lexical_store.upsert(records)
    app = create_app()
    app.dependency_overrides[get_embedding_client] = lambda: FixedEmbeddingClient()
    app.dependency_overrides[get_vector_store] = lambda: semantic_store
    app.dependency_overrides[get_lexical_search_store] = lambda: lexical_store

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query", json={"question": "genExternalSchemas", "max_results": 2}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["search_mode"] == "semantic"
    assert [result["chunk_id"] for result in body["results"]] == [
        "semantic-only",
        "exact-identifier",
    ]


async def test_query_rejects_an_unknown_search_mode() -> None:
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={"question": "How to create custom entity?", "search_mode": "keyword-only"},
        )

    assert response.status_code == 422


async def test_query_without_an_answer_does_not_prepare_neighbouring_context() -> None:
    semantic_store = ContextMustNotBeReadStore()
    record = _record("anchor", text="Schema build guidance.", embedding=[1.0, 0.0])
    await semantic_store.upsert([record])
    app = create_app()
    app.dependency_overrides[get_embedding_client] = lambda: FixedEmbeddingClient()
    app.dependency_overrides[get_vector_store] = lambda: semantic_store
    app.dependency_overrides[get_lexical_search_store] = lambda: InMemoryLexicalSearchStore()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={"question": "How is the schema built?", "include_answer": False},
        )

    assert response.status_code == 200
    assert response.json()["answer"] is None
