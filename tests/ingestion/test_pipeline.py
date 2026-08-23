import shutil
import threading
from pathlib import Path

import knowledge_service.ingestion.pipeline as pipeline
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.ingestion.pdf_parser import OCR_TEXT_THRESHOLD
from knowledge_service.ingestion.pipeline import ingest_pdf, ingest_product_root
from knowledge_service.vector_store.fake import InMemoryVectorStore
from knowledge_service.vector_store.store import VectorRecord
from pytest import MonkeyPatch

FIXTURE = str(Path(__file__).parent.parent / "fixtures" / "sample.pdf")


class ArtifactCheckingEmbeddingClient:
    max_input_bytes: int | None = None

    def __init__(self, artifacts: list[Path]) -> None:
        self._artifacts = artifacts
        self.called = False

    async def embed(self, texts: list[str]) -> list[list[float]]:
        assert all(artifact.is_file() for artifact in self._artifacts)
        self.called = True
        return [[1.0] for _ in texts]


class ByteLimitedEmbeddingClient:
    max_input_bytes: int | None = 400

    async def embed(self, texts: list[str]) -> list[list[float]]:
        assert self.max_input_bytes is not None
        assert all(len(text.encode("utf-8")) <= self.max_input_bytes for text in texts)
        return [[1.0] for _ in texts]


class RecordingEmbeddingClient:
    max_input_bytes: int | None = None

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return [[float(len(self.calls) * 10 + index)] for index, _ in enumerate(texts)]


class RecordingVectorStore(InMemoryVectorStore):
    def __init__(self) -> None:
        super().__init__()
        self.upsert_calls = 0
        self.delete_stale_calls = 0

    async def upsert(self, records: list[VectorRecord]) -> None:
        self.upsert_calls += 1
        await super().upsert(records)

    async def delete_stale_document_chunks(
        self, document_id: str, current_chunk_ids: set[str]
    ) -> None:
        self.delete_stale_calls += 1
        await super().delete_stale_document_chunks(document_id, current_chunk_ids)


async def test_ingest_product_root_materializes_documents_off_the_event_loop(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    source = product_root / "Config" / "guide.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Guide\n\nConfiguration guidance.\n")
    materialization_thread_id: int | None = None
    materialize = pipeline.materialize_product_root

    def observed_materialize(
        root: Path,
        *,
        canonical_root: Path,
        document_type_mapping: dict[str, str],
        reuse_existing_artifacts: bool = False,
        ocr_text_threshold: int = OCR_TEXT_THRESHOLD,
    ) -> list[pipeline.CanonicalDocument]:
        nonlocal materialization_thread_id
        materialization_thread_id = threading.get_ident()
        return materialize(
            root,
            canonical_root=canonical_root,
            document_type_mapping=document_type_mapping,
            reuse_existing_artifacts=reuse_existing_artifacts,
            ocr_text_threshold=ocr_text_threshold,
        )

    monkeypatch.setattr(pipeline, "materialize_product_root", observed_materialize)

    await pipeline.ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Config": "Config"},
        embedding_client=FakeEmbeddingClient(),
        vector_store=InMemoryVectorStore(),
    )

    assert materialization_thread_id is not None
    assert materialization_thread_id != threading.get_ident()


async def test_ingest_pdf_writes_chunks_with_full_metadata_to_the_vector_store(tmp_path: Path) -> None:
    store = InMemoryVectorStore()
    embeddings = FakeEmbeddingClient()

    written = await ingest_pdf(
        FIXTURE,
        product="PolicyCenter",
        document_type="Config",
        canonical_root=tmp_path / "canonical-documents",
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
    assert record.source_path == "PolicyCenter/Config/sample.pdf"
    assert len(record.checksum) == 64
    assert record.embedding


async def test_ingest_pdf_stores_chunks_retrievable_by_their_own_text(tmp_path: Path) -> None:
    # FakeEmbeddingClient is deterministic (same text -> same vector) but not semantic, so
    # this proves the pipeline's embed-then-store wiring, not real similarity ranking.
    store = InMemoryVectorStore()
    embeddings = FakeEmbeddingClient()

    await ingest_pdf(
        FIXTURE,
        product="PolicyCenter",
        document_type="Config",
        canonical_root=tmp_path / "canonical-documents",
        embedding_client=embeddings,
        vector_store=store,
    )

    page_three_chunk = next(r for r in store._records.values() if r.page == 3)
    [question_embedding] = await embeddings.embed([page_three_chunk.text])
    [top_match] = await store.query(question_embedding, max_results=1)

    assert top_match.record.chunk_id == page_three_chunk.chunk_id


async def test_ingest_pdf_uses_the_full_path_below_an_explicit_product_root(
    tmp_path: Path,
) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    first_source = product_root / "Config" / "first" / "guide.pdf"
    second_source = product_root / "Config" / "second" / "guide.pdf"
    first_source.parent.mkdir(parents=True)
    second_source.parent.mkdir(parents=True)
    shutil.copy(FIXTURE, first_source)
    shutil.copy(FIXTURE, second_source)
    store = InMemoryVectorStore()

    for source in (first_source, second_source):
        await ingest_pdf(
            str(source),
            product="PolicyCenter",
            document_type="Config",
            product_root=product_root,
            canonical_root=tmp_path / "canonical-documents",
            embedding_client=FakeEmbeddingClient(),
            vector_store=store,
        )

    assert {record.source_path for record in store._records.values()} == {
        "PolicyCenter/Config/first/guide.pdf",
        "PolicyCenter/Config/second/guide.pdf",
    }
    assert len({record.document_id for record in store._records.values()}) == 2


async def test_ingest_product_root_stores_a_release_version_found_in_document_content(
    tmp_path: Path,
) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    source = product_root / "Release" / "release-notes.md"
    source.parent.mkdir(parents=True)
    source.write_text(
        "# Release notes\n\nProduct Release: 2026.07.0\n\nFixed integration behavior.\n"
    )
    store = InMemoryVectorStore()

    await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Release": "release-notes"},
        embedding_client=FakeEmbeddingClient(),
        vector_store=store,
    )

    assert {record.version for record in store._records.values()} == {"2026.07.0"}


async def test_ingest_product_root_stores_a_version_found_in_the_filename(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    source = product_root / "Release" / "release-notes-2025.11.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Release notes\n\nFixed integration behavior.\n")
    store = InMemoryVectorStore()

    await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Release": "release-notes"},
        embedding_client=FakeEmbeddingClient(),
        vector_store=store,
    )

    assert {record.version for record in store._records.values()} == {"2025.11"}


async def test_ingest_product_root_stores_a_version_found_in_the_document_title(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    source = product_root / "Release" / "release-notes.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Guidewire Cloud 2024.11 release notes\n\nFixed integration behavior.\n")
    store = InMemoryVectorStore()

    await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Release": "release-notes"},
        embedding_client=FakeEmbeddingClient(),
        vector_store=store,
    )

    assert {record.version for record in store._records.values()} == {"2024.11"}


async def test_ingest_product_root_uses_canonical_artifacts_before_embedding(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    pdf = product_root / "Config" / "guide.pdf"
    pdf.parent.mkdir(parents=True)
    shutil.copyfile(FIXTURE, pdf)
    markdown = product_root / "Config" / "Schema Editor" / "extensions.md"
    markdown.parent.mkdir()
    markdown.write_text("# Extensions\n\nUse extension bundles.\n")
    integration_markdown = product_root / "Integ" / "guides" / "webhooks.md"
    integration_markdown.parent.mkdir(parents=True)
    integration_markdown.write_text("# Webhooks\n\nSubscribe to integration events.\n")
    canonical_root = tmp_path / "canonical-documents"
    store = InMemoryVectorStore()
    embeddings = FakeEmbeddingClient()

    summary = await ingest_product_root(
        product_root,
        canonical_root=canonical_root,
        document_type_mapping={"Config": "configuration", "Integ": "integration"},
        embedding_client=embeddings,
        vector_store=store,
    )

    assert summary.documents_ingested == 3
    assert summary.chunks_written == len(store._records)
    assert (canonical_root / "PolicyCenter" / "Config" / "guide.pdf.md").is_file()
    assert (canonical_root / "PolicyCenter" / "Config" / "Schema Editor" / "extensions.md").is_file()
    assert (canonical_root / "PolicyCenter" / "Integ" / "guides" / "webhooks.md").is_file()
    assert {record.product for record in store._records.values()} == {"PolicyCenter"}
    assert {record.document_type for record in store._records.values()} == {"configuration", "integration"}
    assert {record.source_path for record in store._records.values()} == {
        "PolicyCenter/Config/guide.pdf",
        "PolicyCenter/Config/Schema Editor/extensions.md",
        "PolicyCenter/Integ/guides/webhooks.md",
    }
    [question_embedding] = await embeddings.embed(["How are integration events delivered?"])
    matches = await store.query(question_embedding, max_results=8)
    assert {match.record.document_type for match in matches} == {"configuration", "integration"}


async def test_reingesting_uses_an_existing_artifact_without_reparsing_the_pdf(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    pdf = product_root / "Config" / "guide.pdf"
    pdf.parent.mkdir(parents=True)
    shutil.copyfile(FIXTURE, pdf)
    canonical_root = tmp_path / "canonical-documents"
    mapping = {"Config": "configuration"}

    await ingest_product_root(
        product_root,
        canonical_root=canonical_root,
        document_type_mapping=mapping,
        embedding_client=FakeEmbeddingClient(),
        vector_store=InMemoryVectorStore(),
    )
    pdf.write_text("this is no longer a parseable PDF")
    store = InMemoryVectorStore()

    summary = await ingest_product_root(
        product_root,
        canonical_root=canonical_root,
        document_type_mapping=mapping,
        reuse_existing_artifacts=True,
        embedding_client=FakeEmbeddingClient(),
        vector_store=store,
    )

    assert summary.documents_ingested == 1
    assert summary.chunks_written == len(store._records)


async def test_reingesting_a_changed_source_refreshes_its_canonical_artifact(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    markdown = product_root / "Config" / "guide.md"
    markdown.parent.mkdir(parents=True)
    markdown.write_text("# Guide\n\nOld configuration text.\n")
    canonical_root = tmp_path / "canonical-documents"
    mapping = {"Config": "configuration"}

    await ingest_product_root(
        product_root,
        canonical_root=canonical_root,
        document_type_mapping=mapping,
        embedding_client=FakeEmbeddingClient(),
        vector_store=InMemoryVectorStore(),
    )
    markdown.write_text("# Guide\n\nUpdated configuration text.\n")
    store = InMemoryVectorStore()

    await ingest_product_root(
        product_root,
        canonical_root=canonical_root,
        document_type_mapping=mapping,
        embedding_client=FakeEmbeddingClient(),
        vector_store=store,
    )

    assert "Updated configuration text." in (
        canonical_root / "PolicyCenter" / "Config" / "guide.md"
    ).read_text()
    assert {record.text for record in store._records.values()} == {"Updated configuration text."}


async def test_product_ingestion_materializes_every_document_before_embedding(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    for folder in ("Admin", "Config", "Integ", "Release"):
        source = product_root / folder / "guide.md"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(f"# {folder}\n\n{folder} guide text.\n")
    canonical_root = tmp_path / "canonical-documents"
    artifacts = [
        canonical_root / "PolicyCenter" / folder / "guide.md"
        for folder in ("Admin", "Config", "Integ", "Release")
    ]
    embeddings = ArtifactCheckingEmbeddingClient(artifacts)

    await ingest_product_root(
        product_root,
        canonical_root=canonical_root,
        document_type_mapping={folder: folder for folder in ("Admin", "Config", "Integ", "Release")},
        embedding_client=embeddings,
        vector_store=InMemoryVectorStore(),
    )

    assert embeddings.called is True


async def test_product_ingestion_respects_the_embedding_client_input_limit(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    source = product_root / "Config" / "dense.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Dense\n\n" + "x" * 1000)

    await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Config": "Config"},
        embedding_client=ByteLimitedEmbeddingClient(),
        vector_store=InMemoryVectorStore(),
    )


async def test_unchanged_reingestion_skips_embedding_and_vector_writes(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    source = product_root / "Config" / "guide.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Guide\n\nUnchanged configuration text.\n")
    embeddings = RecordingEmbeddingClient()
    store = RecordingVectorStore()

    first = await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Config": "Config"},
        embedding_client=embeddings,
        vector_store=store,
    )
    records_before = dict(store._records)
    store.upsert_calls = 0
    store.delete_stale_calls = 0
    second = await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Config": "Config"},
        embedding_client=embeddings,
        vector_store=store,
    )

    assert first.chunks_written == 1
    assert second.chunks_written == 0
    assert embeddings.calls == [["Unchanged configuration text."]]
    assert store._records == records_before
    assert store.upsert_calls == 0
    assert store.delete_stale_calls == 0


async def test_same_logical_document_under_another_root_reuses_existing_vectors(
    tmp_path: Path,
) -> None:
    first_root = tmp_path / "personal-laptop" / "GuidewireCloudDocs" / "PolicyCenter"
    second_root = tmp_path / "work-laptop" / "documents" / "PolicyCenter"
    for product_root in (first_root, second_root):
        source = product_root / "Config" / "guide.md"
        source.parent.mkdir(parents=True)
        source.write_text("# Guide\n\nPortable configuration guidance.\n")

    embeddings = RecordingEmbeddingClient()
    store = RecordingVectorStore()
    mapping = {"Config": "Config"}

    await ingest_product_root(
        first_root,
        canonical_root=tmp_path / "first-canonical-documents",
        document_type_mapping=mapping,
        embedding_client=embeddings,
        vector_store=store,
    )
    records_before = dict(store._records)
    store.upsert_calls = 0
    store.delete_stale_calls = 0

    summary = await ingest_product_root(
        second_root,
        canonical_root=tmp_path / "second-canonical-documents",
        document_type_mapping=mapping,
        embedding_client=embeddings,
        vector_store=store,
    )

    assert summary.chunks_written == 0
    assert embeddings.calls == [["Portable configuration guidance."]]
    assert store._records == records_before
    assert store.upsert_calls == 0
    assert store.delete_stale_calls == 0
    assert {record.source_path for record in store._records.values()} == {
        "PolicyCenter/Config/guide.md"
    }


async def test_reingestion_backfills_chunk_source_order_without_reembedding(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    source = product_root / "Config" / "guide.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Guide\n\n" + "A" * 1_500)
    embeddings = RecordingEmbeddingClient()
    store = RecordingVectorStore()

    await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Config": "Config"},
        embedding_client=embeddings,
        vector_store=store,
    )
    store._records = {
        chunk_id: record.model_copy(update={"chunk_index": None})
        for chunk_id, record in store._records.items()
    }
    store.upsert_calls = 0

    summary = await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Config": "Config"},
        embedding_client=embeddings,
        vector_store=store,
    )

    assert summary.chunks_written == len(store._records)
    assert embeddings.calls == [["A" * 1_000, "A" * 650]]
    assert store.upsert_calls == 1
    assert {record.chunk_index for record in store._records.values()} == {0, 1}


async def test_updated_document_embeds_only_changed_chunks_and_removes_stale_ones(
    tmp_path: Path,
) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    updated = product_root / "Config" / "updated.md"
    unchanged = product_root / "Integ" / "unchanged.md"
    updated.parent.mkdir(parents=True)
    unchanged.parent.mkdir(parents=True)
    updated.write_text("# Updated\n\n" + "a" * 2000)
    unchanged.write_text("# Unchanged\n\nLeave this document alone.\n")
    embeddings = RecordingEmbeddingClient()
    store = RecordingVectorStore()

    await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Config": "Config", "Integ": "Integ"},
        embedding_client=embeddings,
        vector_store=store,
    )
    stable_chunk_ids = [
        chunk_id
        for chunk_id, record in store._records.items()
        if record.source_path == "PolicyCenter/Config/updated.md" and record.text == "a" * 1000
    ]
    assert len(stable_chunk_ids) == 2
    stable_chunk_id = stable_chunk_ids[1]
    stable_embedding = store._records[stable_chunk_id].embedding
    stale_chunk_id = next(
        chunk_id
        for chunk_id, record in store._records.items()
        if record.source_path == "PolicyCenter/Config/updated.md" and record.text == "a" * 300
    )
    updated.write_text("# Updated\n\n" + "b" * 100 + "a" * 1750)

    summary = await ingest_product_root(
        product_root,
        canonical_root=tmp_path / "canonical-documents",
        document_type_mapping={"Config": "Config", "Integ": "Integ"},
        embedding_client=embeddings,
        vector_store=store,
    )

    assert summary.chunks_written == 2
    assert embeddings.calls[-1] == ["b" * 100 + "a" * 900]
    assert len(embeddings.calls) == 3
    assert store._records[stable_chunk_id].embedding == stable_embedding
    assert stale_chunk_id not in store._records
    assert store.delete_stale_calls == 1
    assert {record.text for record in store._records.values()} == {
        "b" * 100 + "a" * 900,
        "a" * 1000,
        "Leave this document alone.",
    }
