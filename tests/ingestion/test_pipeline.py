from pathlib import Path

from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.ingestion.pipeline import ingest_pdf
from knowledge_service.vector_store.fake import InMemoryVectorStore

FIXTURE = str(Path(__file__).parent.parent / "fixtures" / "sample.pdf")


async def test_ingest_pdf_writes_chunks_with_full_metadata_to_the_vector_store() -> None:
    store = InMemoryVectorStore()
    embeddings = FakeEmbeddingClient()

    written = await ingest_pdf(
        FIXTURE,
        product="PolicyCenter",
        document_type="Config",
        embedding_client=embeddings,
        vector_store=store,
    )

    assert written == len(store._records)
    assert written > 0

    [record] = [r for r in store._records.values() if r.page == 1]
    assert record.title == "Sample PolicyCenter Configuration Guide"
    assert record.product == "PolicyCenter"
    assert record.document_type == "Config"
    assert record.version == "unknown"
    assert record.section == "Chapter 1: Policy Configuration Basics"
    assert record.extraction_method == "text"
    assert record.source_path == str(Path(FIXTURE).resolve())
    assert len(record.checksum) == 64
    assert record.embedding


async def test_ingest_pdf_stores_chunks_retrievable_by_their_own_text() -> None:
    # FakeEmbeddingClient is deterministic (same text -> same vector) but not semantic, so
    # this proves the pipeline's embed-then-store wiring, not real similarity ranking.
    store = InMemoryVectorStore()
    embeddings = FakeEmbeddingClient()

    await ingest_pdf(
        FIXTURE,
        product="PolicyCenter",
        document_type="Config",
        embedding_client=embeddings,
        vector_store=store,
    )

    page_three_chunk = next(r for r in store._records.values() if r.page == 3)
    [question_embedding] = await embeddings.embed([page_three_chunk.text])
    [top_match] = await store.query(question_embedding, max_results=1)

    assert top_match.record.chunk_id == page_three_chunk.chunk_id
