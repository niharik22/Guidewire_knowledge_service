from pathlib import Path

from httpx import ASGITransport, AsyncClient

from knowledge_service.dependencies import (
    get_embedding_client,
    get_lexical_search_store,
    get_vector_store,
)
from knowledge_service.embeddings.audit import EmbeddingUsageAuditor
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.embeddings.usage_store import InMemoryEmbeddingUsageStore
from knowledge_service.main import create_app
from knowledge_service.vector_store.fake import InMemoryLexicalSearchStore, InMemoryVectorStore
from knowledge_service.vector_store.store import VectorRecord


async def test_query_persists_a_query_usage_event_with_the_request_correlation_id() -> None:
    provider = FakeEmbeddingClient()
    [embedding] = await provider.embed(["How are schemas generated?"])
    usage_store = InMemoryEmbeddingUsageStore()
    audited_client = EmbeddingUsageAuditor(
        provider,
        usage_store,
        query_max_input_tokens=4096,
        query_max_calls=1,
        ingestion_max_input_tokens=100_000,
        ingestion_max_calls=100,
    )
    vector_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    record = VectorRecord(
        chunk_id="schemas",
        document_id="document",
        title="Schemas",
        product="PolicyCenter",
        document_type="Integ",
        version="unknown",
        section="Schemas",
        page=1,
        source_path="guide.md",
        checksum="checksum",
        extraction_method="text",
        text="Use genExternalSchemas to create schemas.",
        embedding=embedding,
    )
    await vector_store.upsert([record])
    await lexical_store.upsert([record])
    app = create_app()
    app.dependency_overrides[get_embedding_client] = lambda: audited_client
    app.dependency_overrides[get_vector_store] = lambda: vector_store
    app.dependency_overrides[get_lexical_search_store] = lambda: lexical_store

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query",
            headers={"x-request-id": "usage-query-test"},
            json={"question": "How are schemas generated?"},
        )

    assert response.status_code == 200
    [event] = await usage_store.events()
    assert event.correlation_id == "usage-query-test"
    assert event.operation == "query"
    assert event.outcome == "completed"


async def test_query_returns_429_when_its_server_owned_embedding_limit_is_exceeded() -> None:
    usage_store = InMemoryEmbeddingUsageStore()
    audited_client = EmbeddingUsageAuditor(
        FakeEmbeddingClient(),
        usage_store,
        query_max_input_tokens=3,
        query_max_calls=1,
        ingestion_max_input_tokens=100_000,
        ingestion_max_calls=100,
    )
    app = create_app()
    app.dependency_overrides[get_embedding_client] = lambda: audited_client
    app.dependency_overrides[get_vector_store] = InMemoryVectorStore
    app.dependency_overrides[get_lexical_search_store] = InMemoryLexicalSearchStore

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={"question": "four"},
        )

    assert response.status_code == 429
    assert response.json() == {"detail": "Configured embedding usage limit exceeded."}
    [event] = await usage_store.events()
    assert event.outcome == "limit_exceeded"
