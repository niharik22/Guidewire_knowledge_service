from pathlib import Path

from httpx import ASGITransport, AsyncClient
import httpx2
from openai import RateLimitError

from knowledge_service.dependencies import (
    get_embedding_client,
    get_lexical_search_store,
    get_vector_store,
)
from knowledge_service.embeddings.audit import EmbeddingUsageAuditor
from knowledge_service.embeddings.client import EmbeddingResult
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.embeddings.usage_store import InMemoryEmbeddingUsageStore
from knowledge_service.main import create_app
from knowledge_service.vector_store.fake import InMemoryLexicalSearchStore, InMemoryVectorStore
from knowledge_service.vector_store.store import VectorRecord


class RateLimitedEmbeddingClient:
    max_input_bytes: int | None = None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = httpx2.Response(
            429,
            request=httpx2.Request("POST", "https://provider.test/embeddings"),
        )
        raise RateLimitError("rate limited", response=response, body=None)


class AlwaysRateLimitedUsageProvider:
    max_input_bytes: int | None = None
    max_inputs_per_request = 128

    def __init__(self) -> None:
        self.calls = 0

    @property
    def provider(self) -> str:
        return "openrouter"

    @property
    def model(self) -> str:
        return "rate-limited-model"

    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult:
        self.calls += 1
        response = httpx2.Response(
            429,
            headers={"retry-after": "0"},
            request=httpx2.Request("POST", "https://provider.test/embeddings"),
        )
        raise RateLimitError("rate limited", response=response, body=None)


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


async def test_query_returns_provider_429_without_claiming_a_service_limit() -> None:
    app = create_app()
    app.dependency_overrides[get_embedding_client] = RateLimitedEmbeddingClient
    app.dependency_overrides[get_vector_store] = InMemoryVectorStore
    app.dependency_overrides[get_lexical_search_store] = InMemoryLexicalSearchStore

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={"question": "What does genExternalSchemas do?"},
        )

    assert response.status_code == 429
    assert response.json() == {"detail": "Embedding provider rate limit exceeded. Retry shortly."}


async def test_query_preserves_a_provider_429_when_the_call_cap_prevents_a_retry() -> None:
    provider = AlwaysRateLimitedUsageProvider()
    usage_store = InMemoryEmbeddingUsageStore()
    audited_client = EmbeddingUsageAuditor(
        provider,
        usage_store,
        query_max_input_tokens=4096,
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
            json={"question": "What does genExternalSchemas do?"},
        )

    assert response.status_code == 429
    assert response.json() == {"detail": "Embedding provider rate limit exceeded. Retry shortly."}
    assert provider.calls == 1
    [event] = await usage_store.events()
    assert event.outcome == "provider_failed"
