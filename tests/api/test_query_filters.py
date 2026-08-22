from httpx import ASGITransport, AsyncClient

from knowledge_service.dependencies import (
    get_embedding_client,
    get_lexical_search_store,
    get_vector_store,
)
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.main import create_app
from knowledge_service.vector_store.fake import InMemoryLexicalSearchStore, InMemoryVectorStore
from knowledge_service.vector_store.store import VectorRecord


def _record(
    chunk_id: str,
    *,
    product: str,
    document_type: str,
    version: str,
) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk_id,
        document_id=f"document-{chunk_id}",
        title=f"{product} guide",
        product=product,
        document_type=document_type,
        version=version,
        section="Introduction",
        page=1,
        source_path=f"{chunk_id}.md",
        checksum="checksum",
        extraction_method="text",
        text=f"{product} {document_type} {version}",
        embedding=[1.0] * 16,
    )


async def _client_with_records(records: list[VectorRecord]) -> AsyncClient:
    app = create_app()
    embeddings = FakeEmbeddingClient()
    store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    await store.upsert(records)
    await lexical_store.upsert(records)
    app.dependency_overrides[get_embedding_client] = lambda: embeddings
    app.dependency_overrides[get_vector_store] = lambda: store
    app.dependency_overrides[get_lexical_search_store] = lambda: lexical_store
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_query_narrows_results_when_metadata_filters_are_supplied() -> None:
    async with await _client_with_records(
        [
            _record("policy-config", product="PolicyCenter", document_type="Config", version="2026.07.0"),
            _record("policy-legacy", product="PolicyCenter", document_type="Config", version="2024.11"),
            _record("policy-integ", product="PolicyCenter", document_type="Integ", version="2024.11"),
            _record("claim-config", product="ClaimCenter", document_type="Config", version="2026.07.0"),
        ]
    ) as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={
                "question": "How is configuration set up?",
                "filters": {
                    "product": "PolicyCenter",
                    "document_type": "Config",
                    "version": "2026.07.0",
                },
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert [result["chunk_id"] for result in body["results"]] == ["policy-config"]
    assert body["warnings"] == []


async def test_query_returns_no_results_with_a_warning_when_filters_match_nothing() -> None:
    async with await _client_with_records(
        [_record("policy-config", product="PolicyCenter", document_type="Config", version="2026.07.0")]
    ) as client:
        response = await client.post(
            "/v1/knowledge/query",
            json={
                "question": "How is configuration set up?",
                "filters": {"product": "ClaimCenter"},
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["results"] == []
    assert body["warnings"] == ["No chunks matched the supplied metadata filters."]


async def test_query_searches_the_whole_corpus_when_filters_are_omitted_or_empty() -> None:
    async with await _client_with_records(
        [
            _record("policy-config", product="PolicyCenter", document_type="Config", version="2026.07.0"),
            _record("claim-config", product="ClaimCenter", document_type="Config", version="2026.07.0"),
        ]
    ) as client:
        omitted_response = await client.post(
            "/v1/knowledge/query",
            json={"question": "How is configuration set up?"},
        )
        empty_response = await client.post(
            "/v1/knowledge/query",
            json={"question": "How is configuration set up?", "filters": {}},
        )
        null_response = await client.post(
            "/v1/knowledge/query",
            json={"question": "How is configuration set up?", "filters": None},
        )
        null_field_response = await client.post(
            "/v1/knowledge/query",
            json={"question": "How is configuration set up?", "filters": {"product": None}},
        )

    assert omitted_response.status_code == 200
    assert empty_response.status_code == 200
    assert null_response.status_code == 200
    assert null_field_response.status_code == 200
    omitted_body = omitted_response.json()
    empty_body = empty_response.json()
    null_body = null_response.json()
    null_field_body = null_field_response.json()
    expected_chunk_ids = {
        "policy-config",
        "claim-config",
    }
    assert {result["chunk_id"] for result in omitted_body["results"]} == expected_chunk_ids
    assert {result["chunk_id"] for result in empty_body["results"]} == expected_chunk_ids
    assert {result["chunk_id"] for result in null_body["results"]} == expected_chunk_ids
    assert {result["chunk_id"] for result in null_field_body["results"]} == expected_chunk_ids
    assert omitted_body["filters"] == {"product": None, "document_type": None, "version": None}
    assert empty_body["filters"] == {"product": None, "document_type": None, "version": None}
    assert null_body["filters"] == {"product": None, "document_type": None, "version": None}
    assert null_field_body["filters"] == {"product": None, "document_type": None, "version": None}
    assert omitted_body["warnings"] == []
    assert empty_body["warnings"] == []
    assert null_body["warnings"] == []
    assert null_field_body["warnings"] == []
