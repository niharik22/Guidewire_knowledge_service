from httpx import ASGITransport, AsyncClient
from structlog.testing import capture_logs

from knowledge_service.config.settings import Settings
from knowledge_service.dependencies import (
    get_embedding_client,
    get_lexical_search_store,
    get_vector_store,
)
from knowledge_service.main import create_app
from knowledge_service.vector_store.fake import InMemoryLexicalSearchStore, InMemoryVectorStore
from knowledge_service.vector_store.store import VectorRecord


class CountingEmbeddingClient:
    def __init__(self, *, max_input_bytes: int | None) -> None:
        self.max_input_bytes = max_input_bytes
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[1.0, 0.0] for _ in texts]


def _record() -> VectorRecord:
    return VectorRecord(
        chunk_id="chunk",
        document_id="document",
        title="Guide",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        section="Schemas",
        page=1,
        source_path="guide.md",
        checksum="checksum",
        extraction_method="text",
        text="Run genExternalSchemas to generate externalized schemas.",
        embedding=[1.0, 0.0],
    )


async def test_oversized_semantic_and_hybrid_questions_return_400_without_embedding_calls() -> None:
    embedding_client = CountingEmbeddingClient(max_input_bytes=4)
    app = create_app()
    app.state.settings = Settings(synthesis_enabled=False)
    app.dependency_overrides[get_embedding_client] = lambda: embedding_client
    app.dependency_overrides[get_vector_store] = InMemoryVectorStore
    app.dependency_overrides[get_lexical_search_store] = InMemoryLexicalSearchStore

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for search_mode in ("semantic", "hybrid"):
            with capture_logs() as logs:
                response = await client.post(
                    "/v1/knowledge/query",
                    headers={"x-request-id": "oversized-question"},
                    json={
                        "question": "abcde",
                        "search_mode": search_mode,
                        "include_answer": False,
                    },
                )

            assert response.status_code == 400
            assert response.json() == {
                "detail": "Question exceeds the configured embedding input limit of 4 bytes."
            }
            [log] = logs
            assert log["event"] == "knowledge_query_rejected_question_too_large"
            assert log["correlation_id"] == "oversized-question"
            assert log["question_bytes"] == 5
            assert log["max_input_bytes"] == 4
            assert "abcde" not in str(log)

    assert embedding_client.calls == 0


async def test_operator_override_can_tighten_the_adapter_limit() -> None:
    embedding_client = CountingEmbeddingClient(max_input_bytes=400)
    app = create_app()
    app.state.settings = Settings(query_max_input_bytes=4, synthesis_enabled=False)
    app.dependency_overrides[get_embedding_client] = lambda: embedding_client
    app.dependency_overrides[get_vector_store] = InMemoryVectorStore
    app.dependency_overrides[get_lexical_search_store] = InMemoryLexicalSearchStore

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={"question": "abcde", "include_answer": False},
        )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Question exceeds the configured embedding input limit of 4 bytes."
    }
    assert embedding_client.calls == 0


async def test_accepted_question_uses_the_current_query_response_contract() -> None:
    embedding_client = CountingEmbeddingClient(max_input_bytes=4)
    semantic_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    await semantic_store.upsert([_record()])
    await lexical_store.upsert([_record()])
    app = create_app()
    app.state.settings = Settings(synthesis_enabled=False)
    app.dependency_overrides[get_embedding_client] = lambda: embedding_client
    app.dependency_overrides[get_vector_store] = lambda: semantic_store
    app.dependency_overrides[get_lexical_search_store] = lambda: lexical_store

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={"question": "four", "include_answer": False},
        )

    assert response.status_code == 200
    assert response.json() == {
        "question": "four",
        "filters": {"product": None, "document_type": None, "version": None},
        "search_mode": "semantic",
        "results": [
            {
                "chunk_id": "chunk",
                "document_id": "document",
                "title": "Guide",
                "product": "PolicyCenter",
                "document_type": "Config",
                "version": "unknown",
                "section": "Schemas",
                "page": 1,
                "score": 1.0,
                "extraction_method": "text",
                "text": "Run genExternalSchemas to generate externalized schemas.",
            }
        ],
        "answer": None,
        "confidence": "HIGH",
        "warnings": [],
    }
    assert embedding_client.calls == 1
