import asyncio
from dataclasses import dataclass
from pathlib import Path

from ..embeddings.client import EmbeddingClient
from ..embeddings.audit import EmbeddingOperation, embedding_operation
from ..vector_store.store import VectorRecord, VectorStore
from .canonical_documents import (
    canonical_artifact_path,
    materialize_markdown,
    materialize_pdf,
    pdf_artifact_matches_ocr_configuration,
    source_checksum,
)
from .chunker import ChunkInput, chunk_document
from .crawler import SourceDocument, discover_documents
from .identity import document_id_for, logical_source_path
from .markdown_parser import parse_markdown
from .pdf_parser import OCR_TEXT_THRESHOLD, ParsedDocument
from .version import extract_version


@dataclass(frozen=True)
class IngestionSummary:
    documents_ingested: int
    chunks_written: int


@dataclass(frozen=True)
class CanonicalDocument:
    source: SourceDocument
    artifact_path: Path


async def ingest_pdf(
    path: str,
    *,
    product: str,
    document_type: str,
    product_root: Path | None = None,
    canonical_root: Path,
    reuse_existing_artifact: bool = False,
    ocr_text_threshold: int = OCR_TEXT_THRESHOLD,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> int:
    """Ingest one PDF through its persisted canonical Markdown artifact.

    ``product_root`` preserves the complete product-relative source path for a
    direct ingestion.  Callers that omit it retain the historical convenience
    behavior of treating the file as ``<document_type>/<filename>``.
    """
    source_path = Path(path)
    if product_root is None:
        source_root = source_path.parent
        relative_source_path = Path(document_type) / source_path.name
    else:
        source_root = product_root
        try:
            relative_source_path = source_path.resolve().relative_to(product_root.resolve())
        except ValueError as error:
            raise ValueError("path must be located below product_root") from error
    source_identity = logical_source_path(product, relative_source_path)
    async with embedding_operation(embedding_client, EmbeddingOperation.INGESTION):
        return await _ingest_parsed_document(
            await asyncio.to_thread(
                _load_canonical_document,
                source_path,
                product_root=source_root,
                canonical_root=canonical_root,
                reuse_existing_artifact=reuse_existing_artifact,
                ocr_text_threshold=ocr_text_threshold,
            ),
            source_path=source_identity,
            document_id=document_id_for(source_identity),
            product=product,
            document_type=document_type,
            embedding_client=embedding_client,
            vector_store=vector_store,
        )


async def ingest_product_root(
    product_root: Path,
    *,
    canonical_root: Path,
    document_type_mapping: dict[str, str],
    reuse_existing_artifacts: bool = False,
    ocr_text_threshold: int = OCR_TEXT_THRESHOLD,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> IngestionSummary:
    """Materialize a product corpus first, then embed and store every artifact."""
    canonical_documents = await asyncio.to_thread(
        materialize_product_root,
        product_root,
        canonical_root=canonical_root,
        document_type_mapping=document_type_mapping,
        reuse_existing_artifacts=reuse_existing_artifacts,
        ocr_text_threshold=ocr_text_threshold,
    )
    chunks_written = 0
    async with embedding_operation(embedding_client, EmbeddingOperation.INGESTION):
        for document in canonical_documents:
            chunks_written += await _vectorize_canonical_document(
                document,
                embedding_client=embedding_client,
                vector_store=vector_store,
            )
    return IngestionSummary(
        documents_ingested=len(canonical_documents),
        chunks_written=chunks_written,
    )


def materialize_product_root(
    product_root: Path,
    *,
    canonical_root: Path,
    document_type_mapping: dict[str, str],
    reuse_existing_artifacts: bool = False,
    ocr_text_threshold: int = OCR_TEXT_THRESHOLD,
) -> list[CanonicalDocument]:
    """Create or refresh every canonical artifact before any embedding work begins."""
    documents = discover_documents(product_root, document_type_mapping=document_type_mapping)
    return [
        _materialize_source_document(
            document,
            product_root=product_root,
            canonical_root=canonical_root,
            reuse_existing_artifact=reuse_existing_artifacts,
            ocr_text_threshold=ocr_text_threshold,
        )
        for document in documents
    ]


async def _vectorize_canonical_document(
    document: CanonicalDocument,
    *,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> int:
    return await _ingest_parsed_document(
        await asyncio.to_thread(parse_markdown, document.artifact_path),
        source_path=document.source.logical_path,
        document_id=document_id_for(document.source.logical_path),
        product=document.source.product,
        document_type=document.source.document_type,
        embedding_client=embedding_client,
        vector_store=vector_store,
    )


def _materialize_source_document(
    document: SourceDocument,
    *,
    product_root: Path,
    canonical_root: Path,
    reuse_existing_artifact: bool,
    ocr_text_threshold: int,
) -> CanonicalDocument:
    artifact = canonical_artifact_path(document.path, product_root, canonical_root)
    _load_canonical_document(
        document.path,
        product_root=product_root,
        canonical_root=canonical_root,
        reuse_existing_artifact=reuse_existing_artifact,
        ocr_text_threshold=ocr_text_threshold,
    )
    return CanonicalDocument(source=document, artifact_path=artifact)


def _load_canonical_document(
    source_path: Path,
    *,
    product_root: Path,
    canonical_root: Path,
    reuse_existing_artifact: bool,
    ocr_text_threshold: int,
) -> ParsedDocument:
    artifact = canonical_artifact_path(source_path, product_root, canonical_root)
    existing_document = parse_markdown(artifact) if artifact.exists() else None
    if existing_document is not None and (
        reuse_existing_artifact
        or (
            existing_document.checksum == source_checksum(source_path)
            and (
                source_path.suffix.lower() != ".pdf"
                or pdf_artifact_matches_ocr_configuration(artifact, ocr_text_threshold)
            )
        )
    ):
        return existing_document

    if source_path.suffix.lower() == ".pdf":
        materialize_pdf(
            source_path,
            product_root=product_root,
            canonical_root=canonical_root,
            ocr_text_threshold=ocr_text_threshold,
        )
    else:
        materialize_markdown(
            source_path,
            product_root=product_root,
            canonical_root=canonical_root,
        )
    return parse_markdown(artifact)


async def _ingest_parsed_document(
    parsed: ParsedDocument,
    *,
    source_path: str,
    document_id: str,
    product: str,
    document_type: str,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> int:
    version = extract_version(parsed, Path(source_path))

    chunks = await asyncio.to_thread(
        chunk_document,
        parsed,
        document_id=document_id,
        product=product,
        document_type=document_type,
        version=version,
        source_path=source_path,
        max_chunk_bytes=embedding_client.max_input_bytes,
    )
    existing_records = {
        record.chunk_id: record for record in await vector_store.document_records(document_id)
    }
    records_to_upsert: list[VectorRecord] = []
    chunks_to_embed: list[ChunkInput] = []
    for chunk in chunks:
        existing_record = existing_records.get(chunk.chunk_id)
        if existing_record is None or existing_record.text != chunk.text:
            chunks_to_embed.append(chunk)
        elif not _record_metadata_matches_chunk(existing_record, chunk):
            records_to_upsert.append(_vector_record(chunk, existing_record.embedding))

    if chunks_to_embed:
        embeddings = await embedding_client.embed([chunk.text for chunk in chunks_to_embed])
        records_to_upsert.extend(
            _vector_record(chunk, embedding)
            for chunk, embedding in zip(chunks_to_embed, embeddings, strict=True)
        )
    if records_to_upsert:
        await vector_store.upsert(records_to_upsert)
    current_chunk_ids = {chunk.chunk_id for chunk in chunks}
    if existing_records.keys() - current_chunk_ids:
        await vector_store.delete_stale_document_chunks(document_id, current_chunk_ids)
    return len(records_to_upsert)


def _vector_record(chunk: ChunkInput, embedding: list[float]) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk.chunk_id,
        document_id=chunk.document_id,
        title=chunk.title,
        product=chunk.product,
        document_type=chunk.document_type,
        version=chunk.version,
        section=chunk.section,
        page=chunk.page,
        source_path=chunk.source_path,
        checksum=chunk.checksum,
        extraction_method=chunk.extraction_method,
        text=chunk.text,
        embedding=embedding,
        chunk_index=chunk.chunk_index,
    )


def _record_metadata_matches_chunk(record: VectorRecord, chunk: ChunkInput) -> bool:
    return (
        record.document_id == chunk.document_id
        and record.title == chunk.title
        and record.product == chunk.product
        and record.document_type == chunk.document_type
        and record.version == chunk.version
        and record.section == chunk.section
        and record.page == chunk.page
        and record.source_path == chunk.source_path
        and record.checksum == chunk.checksum
        and record.extraction_method == chunk.extraction_method
        and record.chunk_index == chunk.chunk_index
    )
