import shutil
from pathlib import Path

from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.ingestion.pipeline import ingest_pdf, ingest_product_root
from knowledge_service.vector_store.fake import InMemoryVectorStore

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
    assert record.source_path == str(Path(FIXTURE).resolve())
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
    assert all(str(product_root) in record.source_path for record in store._records.values())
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
