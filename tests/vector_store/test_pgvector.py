from knowledge_service.vector_store.pgvector import _record_batches
from knowledge_service.vector_store.store import VectorRecord


def test_record_batches_keep_large_upserts_below_the_safe_limit() -> None:
    records = [_record(str(index)) for index in range(2501)]

    batches = list(_record_batches(records))

    assert [len(batch) for batch in batches] == [1000, 1000, 501]
    assert sum(len(batch) for batch in batches) == len(records)


def _record(chunk_id: str) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk_id,
        document_id="document",
        title="Title",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        section="Section",
        page=1,
        source_path="/corpus/document.pdf",
        checksum="checksum",
        extraction_method="text",
        text="text",
        embedding=[1.0],
    )
