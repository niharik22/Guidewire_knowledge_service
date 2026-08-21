import hashlib
from dataclasses import dataclass
from pathlib import Path

from ..embeddings.client import EmbeddingClient
from ..vector_store.store import VectorRecord, VectorStore
from .canonical_documents import (
    canonical_artifact_path,
    materialize_markdown,
    materialize_pdf,
    source_checksum,
)
from .chunker import chunk_document
from .crawler import SourceDocument, discover_documents
from .markdown_parser import parse_markdown
from .pdf_parser import ParsedDocument


@dataclass(frozen=True)
class IngestionSummary:
    documents_ingested: int
    chunks_written: int


async def ingest_pdf(
    path: str,
    *,
    product: str,
    document_type: str,
    canonical_root: Path,
    reuse_existing_artifact: bool = False,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> int:
    """Ingest one PDF through its persisted canonical Markdown artifact."""
    source_path = Path(path)
    product_root = source_path.parent
    return await _ingest_parsed_document(
        _load_canonical_document(
            source_path,
            product_root=product_root,
            canonical_root=canonical_root,
            reuse_existing_artifact=reuse_existing_artifact,
        ),
        source_path=source_path,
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
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> IngestionSummary:
    """Ingest a product corpus through its persisted canonical Markdown artifacts."""
    documents = discover_documents(product_root, document_type_mapping=document_type_mapping)
    chunks_written = 0
    for document in documents:
        chunks_written += await _ingest_source_document(
            document,
            product_root=product_root,
            canonical_root=canonical_root,
            reuse_existing_artifact=reuse_existing_artifacts,
            embedding_client=embedding_client,
            vector_store=vector_store,
        )
    return IngestionSummary(
        documents_ingested=len(documents),
        chunks_written=chunks_written,
    )


async def _ingest_source_document(
    document: SourceDocument,
    *,
    product_root: Path,
    canonical_root: Path,
    reuse_existing_artifact: bool,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> int:
    return await _ingest_parsed_document(
        _load_canonical_document(
            document.path,
            product_root=product_root,
            canonical_root=canonical_root,
            reuse_existing_artifact=reuse_existing_artifact,
        ),
        source_path=document.path,
        product=document.product,
        document_type=document.document_type,
        embedding_client=embedding_client,
        vector_store=vector_store,
    )


def _load_canonical_document(
    source_path: Path,
    *,
    product_root: Path,
    canonical_root: Path,
    reuse_existing_artifact: bool,
) -> ParsedDocument:
    artifact = canonical_artifact_path(source_path, product_root, canonical_root)
    existing_document = parse_markdown(artifact) if artifact.exists() else None
    if existing_document is not None and (
        reuse_existing_artifact
        or existing_document.checksum == source_checksum(source_path)
    ):
        return existing_document

    if source_path.suffix.lower() == ".pdf":
        materialize_pdf(
            source_path,
            product_root=product_root,
            canonical_root=canonical_root,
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
    source_path: Path,
    product: str,
    document_type: str,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> int:
    resolved_path = str(source_path.resolve())
    document_id = hashlib.sha256(resolved_path.encode()).hexdigest()

    chunks = chunk_document(
        parsed,
        document_id=document_id,
        product=product,
        document_type=document_type,
        version="unknown",
        source_path=resolved_path,
    )
    if not chunks:
        return 0

    embeddings = await embedding_client.embed([chunk.text for chunk in chunks])
    records = [
        VectorRecord(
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
        )
        for chunk, embedding in zip(chunks, embeddings, strict=True)
    ]
    await vector_store.upsert(records)
    return len(records)
