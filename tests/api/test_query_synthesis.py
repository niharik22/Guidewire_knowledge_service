import asyncio
from decimal import Decimal

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from structlog.testing import capture_logs

from knowledge_service.dependencies import (
    get_app_settings,
    get_embedding_client,
    get_lexical_search_store,
    get_llm_client,
    get_vector_store,
)
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.llm.client import LLMResponse, Message
from knowledge_service.llm.audit import GenerationRateCard, GenerationUsageAuditor
from knowledge_service.llm.fake import FakeLLMClient
from knowledge_service.main import create_app
from knowledge_service.vector_store.pgvector import PgvectorStore
from knowledge_service.vector_store.store import VectorRecord

TABLE_NAME = "ticket12_query_synthesis_test"


class RaisesIfCalledLLMClient:
    """Fails the test if the LLM is invoked, for asserting a synthesis call was skipped."""

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
        raise AssertionError("LLMClient.generate must not be called")


async def _seeded_app(
    *,
    llm_client: object = None,
    synthesis_enabled: bool = True,
    synthesis_timeout_seconds: float = 60,
) -> FastAPI:
    app = create_app()
    app.state.embedding_client = FakeEmbeddingClient()
    app.state.llm_client = (
        llm_client
        if llm_client is not None
        else GenerationUsageAuditor(FakeLLMClient(), timeout_seconds=synthesis_timeout_seconds)
    )
    app.state.settings = app.state.settings.model_copy(
        update={
            "synthesis_enabled": synthesis_enabled,
            "synthesis_timeout_seconds": synthesis_timeout_seconds,
        }
    )
    store = PgvectorStore(app.state.engine, dimensions=16, table_name=TABLE_NAME)
    await store.ensure_schema()
    async with app.state.engine.begin() as conn:
        await conn.execute(text(f"DELETE FROM {TABLE_NAME}"))
    await store.upsert(
        [
            VectorRecord(
                chunk_id="c1",
                document_id="guide-a",
                title="Integration guide",
                product="PolicyCenter",
                document_type="Integ",
                version="2026.07.0",
                section="Externalized schemas",
                page=1,
                source_path="guide.md",
                checksum="checksum",
                extraction_method="text",
                text="Set genExternalSchemas=true in your config, then restart the server.",
                embedding=[1.0] * 16,
                chunk_index=0,
            )
        ]
    )
    app.state.vector_store = store
    app.dependency_overrides[get_embedding_client] = lambda: app.state.embedding_client
    app.dependency_overrides[get_vector_store] = lambda: store
    app.dependency_overrides[get_lexical_search_store] = lambda: store
    app.dependency_overrides[get_llm_client] = lambda: app.state.llm_client
    app.dependency_overrides[get_app_settings] = lambda: app.state.settings
    return app


async def _cleanup(app: FastAPI) -> None:
    async with app.state.engine.begin() as conn:
        await conn.execute(text(f"DROP TABLE IF EXISTS {TABLE_NAME}"))
    await app.state.engine.dispose()


async def test_include_answer_true_synthesizes_a_cited_answer_and_keeps_results() -> None:
    app = await _seeded_app()
    try:
        with capture_logs() as logs:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                response = await client.post(
                    "/v1/knowledge/query",
                    json={"question": "How do I enable genExternalSchemas?"},
                )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] is not None
    assert "[c1]" in body["answer"]
    assert len(body["results"]) == 1
    assert body["results"][0]["chunk_id"] == "c1"
    assert body["warnings"] == []
    assert any(event["event"] == "generation_usage_recorded" for event in logs)


async def test_include_answer_false_never_calls_the_llm() -> None:
    app = await _seeded_app(llm_client=RaisesIfCalledLLMClient())
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={"question": "How do I enable genExternalSchemas?", "include_answer": False},
            )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] is None
    assert len(body["results"]) == 1


async def test_zero_matches_returns_the_canned_no_evidence_answer_without_calling_the_llm() -> None:
    app = await _seeded_app(llm_client=RaisesIfCalledLLMClient())
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={
                    "question": "How do I enable genExternalSchemas?",
                    "filters": {"product": "ClaimCenter"},
                },
            )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "No relevant documentation was found for this question."
    assert body["results"] == []


async def test_synthesis_enabled_false_forces_answer_null_even_with_matches() -> None:
    app = await _seeded_app(llm_client=RaisesIfCalledLLMClient(), synthesis_enabled=False)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={"question": "How do I enable genExternalSchemas?"},
            )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] is None
    assert len(body["results"]) == 1


async def test_include_results_false_returns_empty_results_but_keeps_the_answer() -> None:
    app = await _seeded_app()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={"question": "How do I enable genExternalSchemas?", "include_results": False},
            )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["results"] == []
    assert body["answer"] is not None
    assert "Set genExternalSchemas=true" not in body["answer"]


async def test_include_results_false_stays_empty_even_when_synthesis_fails() -> None:
    class BadCitationLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            return LLMResponse(content="Set the flag. [not-a-real-chunk-id]")

    app = await _seeded_app(llm_client=BadCitationLLMClient())
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={"question": "How do I enable genExternalSchemas?", "include_results": False},
            )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["results"] == []
    assert body["answer"] is None
    assert "Answer synthesis failed." in body["warnings"]


async def test_synthesis_failure_never_fails_the_request_and_keeps_results() -> None:
    class FailingLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            raise RuntimeError("provider unavailable")

    app = await _seeded_app(llm_client=FailingLLMClient())
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={"question": "How do I enable genExternalSchemas?"},
            )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] is None
    assert len(body["results"]) == 1
    assert "Answer synthesis failed." in body["warnings"]


async def test_synthesis_timeout_never_fails_the_request_and_keeps_results() -> None:
    class HangingLLMClient:
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    app = await _seeded_app(
        llm_client=HangingLLMClient(), synthesis_timeout_seconds=0.01
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={"question": "How do I enable genExternalSchemas?"},
            )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] is None
    assert len(body["results"]) == 1
    assert "Answer synthesis failed." in body["warnings"]


async def test_generation_cost_ceiling_keeps_retrieval_results_and_returns_a_clear_warning() -> None:
    audited_client = GenerationUsageAuditor(
        RaisesIfCalledLLMClient(),
        timeout_seconds=1,
        limits_enabled=True,
        rate_card=GenerationRateCard(
            version="test-card",
            input_cost_per_million_tokens_usd=Decimal("1"),
            output_cost_per_million_tokens_usd=Decimal("1"),
        ),
        max_estimated_cost_usd=Decimal("0.000001"),
    )
    app = await _seeded_app(llm_client=audited_client)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/v1/knowledge/query",
                json={"question": "How do I enable genExternalSchemas?"},
            )
    finally:
        await _cleanup(app)

    assert response.status_code == 200
    body = response.json()
    assert body["answer"] is None
    assert len(body["results"]) == 1
    assert "Configured generation usage limit exceeded." in body["warnings"]
