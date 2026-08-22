from knowledge_service.retrieval.context import EvidenceContextBuilder
from knowledge_service.vector_store.fake import InMemoryVectorStore
from knowledge_service.vector_store.store import VectorMatch, VectorRecord


def _record(
    chunk_id: str,
    *,
    document_id: str = "guide-a",
    page: int = 1,
    section: str = "Externalized schemas",
    chunk_index: int | None = 0,
    text: str,
) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk_id,
        document_id=document_id,
        title="Integration guide",
        product="PolicyCenter",
        document_type="Integ",
        version="2026.07.0",
        section=section,
        page=page,
        source_path="guide.md",
        checksum="checksum",
        extraction_method="text",
        text=text,
        embedding=[1.0, 0.0],
        chunk_index=chunk_index,
    )


async def test_evidence_context_includes_adjacent_source_chunks_but_never_crosses_page_section_or_document() -> None:
    store = InMemoryVectorStore()
    before = _record("before", chunk_index=0, text="Run the genExternalSchemas build task.")
    anchor = _record("anchor", chunk_index=1, text="It externalizes every defined schema by default.")
    other_section = _record(
        "other-section", page=2, section="Unrelated", chunk_index=0, text="Unrelated guidance."
    )
    other_document = _record(
        "other-document", document_id="guide-b", chunk_index=0, text="Other document guidance."
    )
    await store.upsert([before, anchor, other_section, other_document])
    builder = EvidenceContextBuilder(store, max_neighbors_per_anchor=2, max_total_characters=1_000)

    evidence = await builder.prepare([VectorMatch(record=anchor, score=0.9)])

    assert [match.record.chunk_id for match in evidence.anchors] == ["anchor"]
    assert len(evidence.windows) == 1
    assert [chunk.record.chunk_id for chunk in evidence.windows[0].chunks] == ["before", "anchor"]
    assert evidence.windows[0].document_id == "guide-a"
    assert evidence.windows[0].page == 1
    assert evidence.windows[0].section == "Externalized schemas"


async def test_evidence_context_removes_repeated_chunk_overlap_from_neighbour_text() -> None:
    store = InMemoryVectorStore()
    anchor = _record("anchor", chunk_index=0, text="Configure the schema. Shared overlap")
    neighbour = _record("neighbour", chunk_index=1, text="Shared overlap then generate the files.")
    await store.upsert([anchor, neighbour])
    builder = EvidenceContextBuilder(store, max_neighbors_per_anchor=1, max_total_characters=1_000)

    evidence = await builder.prepare([VectorMatch(record=anchor, score=0.9)])

    assert [chunk.record.chunk_id for chunk in evidence.windows[0].chunks] == ["anchor", "neighbour"]
    assert [chunk.text for chunk in evidence.windows[0].chunks] == [
        "Configure the schema. Shared overlap",
        "then generate the files.",
    ]


async def test_evidence_context_keeps_ranked_anchors_before_lower_priority_neighbours_when_budget_is_exhausted() -> None:
    store = InMemoryVectorStore()
    first_anchor = _record("first-anchor", document_id="guide-a", text="First anchor.")
    first_neighbour = _record("first-neighbour", document_id="guide-a", chunk_index=1, text="Nearby text.")
    second_anchor = _record("second-anchor", document_id="guide-b", text="Second anchor.")
    await store.upsert([first_anchor, first_neighbour, second_anchor])
    builder = EvidenceContextBuilder(
        store,
        max_neighbors_per_anchor=1,
        max_total_characters=len(first_anchor.text) + len(second_anchor.text),
    )

    evidence = await builder.prepare(
        [
            VectorMatch(record=first_anchor, score=0.9),
            VectorMatch(record=second_anchor, score=0.8),
        ]
    )

    assert [
        chunk.record.chunk_id for window in evidence.windows for chunk in window.chunks
    ] == ["first-anchor", "second-anchor"]
    assert evidence.character_count <= len(first_anchor.text) + len(second_anchor.text)


async def test_evidence_context_truncates_an_oversized_top_anchor_before_considering_lower_ranked_material() -> None:
    store = InMemoryVectorStore()
    top_anchor = _record("top-anchor", document_id="guide-a", text="A" * 30)
    lower_anchor = _record("lower-anchor", document_id="guide-b", text="Lower anchor.")
    await store.upsert([top_anchor, lower_anchor])
    builder = EvidenceContextBuilder(store, max_neighbors_per_anchor=1, max_total_characters=10)

    evidence = await builder.prepare(
        [
            VectorMatch(record=top_anchor, score=0.9),
            VectorMatch(record=lower_anchor, score=0.8),
        ]
    )

    assert [
        chunk.record.chunk_id for window in evidence.windows for chunk in window.chunks
    ] == ["top-anchor"]
    assert evidence.windows[0].chunks[0].text == "A" * 9 + "…"
    assert evidence.character_count == 10


async def test_evidence_context_does_not_guess_neighbours_for_legacy_chunks_without_source_order() -> None:
    store = InMemoryVectorStore()
    anchor = _record("anchor", chunk_index=None, text="Anchor from the legacy table.")
    unknown_order = _record("unknown-order", chunk_index=None, text="Potentially unrelated legacy chunk.")
    await store.upsert([anchor, unknown_order])
    builder = EvidenceContextBuilder(store, max_neighbors_per_anchor=2, max_total_characters=1_000)

    evidence = await builder.prepare([VectorMatch(record=anchor, score=0.9)])

    assert [chunk.record.chunk_id for chunk in evidence.windows[0].chunks] == ["anchor"]


async def test_evidence_context_can_disable_neighbours_without_hiding_the_anchor() -> None:
    store = InMemoryVectorStore()
    anchor = _record("anchor", chunk_index=0, text="Anchor text.")
    neighbour = _record("neighbour", chunk_index=1, text="Neighbour text.")
    await store.upsert([anchor, neighbour])
    builder = EvidenceContextBuilder(store, max_neighbors_per_anchor=0, max_total_characters=1_000)

    evidence = await builder.prepare([VectorMatch(record=anchor, score=0.9)])

    assert [chunk.record.chunk_id for chunk in evidence.windows[0].chunks] == ["anchor"]


async def test_evidence_context_enforces_the_per_anchor_neighbour_character_limit() -> None:
    store = InMemoryVectorStore()
    before = _record("before", chunk_index=0, text="B" * 20)
    anchor = _record("anchor", chunk_index=1, text="Anchor text.")
    after = _record("after", chunk_index=2, text="After.")
    await store.upsert([before, anchor, after])
    builder = EvidenceContextBuilder(
        store,
        max_neighbors_per_anchor=2,
        max_neighbor_characters_per_anchor=10,
        max_total_characters=1_000,
    )

    evidence = await builder.prepare([VectorMatch(record=anchor, score=0.9)])

    assert [chunk.record.chunk_id for chunk in evidence.windows[0].chunks] == ["anchor", "after"]
