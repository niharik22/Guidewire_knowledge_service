import structlog

from knowledge_service.retrieval.hybrid import HybridRetriever
from knowledge_service.vector_store.fake import InMemoryLexicalSearchStore, InMemoryVectorStore
from knowledge_service.vector_store.store import VectorRecord


def _record(
    chunk_id: str,
    *,
    text: str,
    embedding: list[float],
    product: str = "PolicyCenter",
) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk_id,
        document_id=f"document-{chunk_id}",
        title="Guide",
        product=product,
        document_type="Config",
        version="2026.07.0",
        section="Configuration",
        page=1,
        source_path="guide.md",
        checksum="checksum",
        extraction_method="text",
        text=text,
        embedding=embedding,
    )


class FixedEmbeddingClient:
    max_input_bytes: int | None = None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]


async def test_hybrid_retriever_returns_lexical_matches_when_semantic_search_finds_none() -> None:
    semantic_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    record = _record(
        "exact-identifier",
        text="Use the genExternalSchemas build task for externalized schemas.",
        embedding=[0.0, 1.0],
    )
    await semantic_store.upsert([record])
    await lexical_store.upsert([record])
    retriever = HybridRetriever(FixedEmbeddingClient(), semantic_store, lexical_store)

    matches = await retriever.retrieve("genExternalSchemas", max_results=8)

    assert [match.record.chunk_id for match in matches] == ["exact-identifier"]


async def test_hybrid_retriever_returns_semantic_matches_when_lexical_search_finds_none() -> None:
    semantic_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    record = _record(
        "semantic-match",
        text="Configuration guidance for the product model.",
        embedding=[1.0, 0.0],
    )
    await semantic_store.upsert([record])
    await lexical_store.upsert([record])
    retriever = HybridRetriever(FixedEmbeddingClient(), semantic_store, lexical_store)

    matches = await retriever.retrieve("A paraphrased natural language question", max_results=8)

    assert [match.record.chunk_id for match in matches] == ["semantic-match"]


async def test_hybrid_retriever_merges_overlapping_candidates_with_rrf() -> None:
    semantic_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    semantic_only = _record(
        "semantic-only",
        text="Configuration guidance.",
        embedding=[1.0, 0.0],
    )
    both = _record(
        "both",
        text="The ErrorCode X123 identifies the failed rule.",
        embedding=[0.9, 0.1],
    )
    await semantic_store.upsert([semantic_only, both])
    await lexical_store.upsert([semantic_only, both])
    retriever = HybridRetriever(FixedEmbeddingClient(), semantic_store, lexical_store)

    matches = await retriever.retrieve("ErrorCode X123", max_results=8)

    assert [match.record.chunk_id for match in matches] == ["both", "semantic-only"]
    assert matches[0].score > matches[1].score


async def test_hybrid_retriever_applies_metadata_filters_to_both_candidate_channels() -> None:
    semantic_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    policy_record = _record(
        "policy",
        text="Configure ErrorCode X123.",
        embedding=[1.0, 0.0],
    )
    claim_record = _record(
        "claim",
        text="Configure ErrorCode X123.",
        embedding=[1.0, 0.0],
        product="ClaimCenter",
    )
    await semantic_store.upsert([policy_record, claim_record])
    await lexical_store.upsert([policy_record, claim_record])
    retriever = HybridRetriever(FixedEmbeddingClient(), semantic_store, lexical_store)

    matches = await retriever.retrieve(
        "ErrorCode X123", filters={"product": "ClaimCenter"}, max_results=8
    )

    assert [match.record.chunk_id for match in matches] == ["claim"]


async def test_hybrid_retriever_logs_channel_candidate_counts_without_question_text() -> None:
    semantic_store = InMemoryVectorStore()
    lexical_store = InMemoryLexicalSearchStore()
    record = _record("match", text="ErrorCode X123", embedding=[1.0, 0.0])
    await semantic_store.upsert([record])
    await lexical_store.upsert([record])
    retriever = HybridRetriever(FixedEmbeddingClient(), semantic_store, lexical_store)

    with structlog.testing.capture_logs() as captured:
        await retriever.retrieve("ErrorCode X123", filters={"product": "PolicyCenter"})

    assert captured == [
        {
            "event": "hybrid_retrieval_completed",
            "semantic_candidate_count": 1,
            "lexical_candidate_count": 1,
            "result_count": 1,
            "metadata_filters_applied": True,
            "log_level": "info",
        }
    ]
