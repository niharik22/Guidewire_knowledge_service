from knowledge_service.vector_store.fake import InMemoryVectorStore
from knowledge_service.vector_store.store import VectorRecord


def _record(chunk_id: str, embedding: list[float], **overrides: str) -> VectorRecord:
    defaults: dict[str, object] = dict(
        chunk_id=chunk_id,
        document_id="doc-1",
        title="Doc",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        section="Intro",
        page=1,
        source_path="doc.pdf",
        checksum="abc",
        extraction_method="text",
        text="chunk text",
        embedding=embedding,
    )
    defaults.update(overrides)
    return VectorRecord(**defaults)  # type: ignore[arg-type]


async def test_query_ranks_results_by_similarity_to_the_query_embedding() -> None:
    store = InMemoryVectorStore()
    await store.upsert(
        [
            _record("c1", [1.0, 0.0]),
            _record("c2", [0.0, 1.0]),
        ]
    )

    matches = await store.query([1.0, 0.0], max_results=2)

    assert [m.record.chunk_id for m in matches] == ["c1", "c2"]


async def test_query_applies_metadata_filters() -> None:
    store = InMemoryVectorStore()
    await store.upsert(
        [
            _record("c1", [1.0, 0.0], product="PolicyCenter"),
            _record("c2", [1.0, 0.0], product="ClaimCenter"),
        ]
    )

    matches = await store.query([1.0, 0.0], filters={"product": "ClaimCenter"}, max_results=10)

    assert [m.record.chunk_id for m in matches] == ["c2"]


async def test_query_respects_max_results() -> None:
    store = InMemoryVectorStore()
    await store.upsert([_record(f"c{i}", [1.0, 0.0]) for i in range(5)])

    matches = await store.query([1.0, 0.0], max_results=2)

    assert len(matches) == 2


async def test_upsert_by_chunk_id_replaces_rather_than_duplicates() -> None:
    store = InMemoryVectorStore()
    await store.upsert([_record("c1", [1.0, 0.0], text="first version")])
    await store.upsert([_record("c1", [1.0, 0.0], text="second version")])

    matches = await store.query([1.0, 0.0], max_results=10)

    assert len(matches) == 1
    assert matches[0].record.text == "second version"
