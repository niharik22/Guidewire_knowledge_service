import hashlib
from pathlib import Path

from ..embeddings.client import EmbeddingClient
from ..vector_store.store import VectorRecord, VectorStore
from .chunker import chunk_document
from .pdf_parser import parse_pdf


async def ingest_pdf(
    path: str,
    *,
    product: str,
    document_type: str,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
) -> int:
    """Parses, chunks, embeds, and stores one PDF. Returns the number of chunks written."""
    parsed = parse_pdf(path)
    resolved_path = str(Path(path).resolve())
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
