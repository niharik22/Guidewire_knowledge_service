import hashlib
from dataclasses import dataclass
from typing import Literal

from .pdf_parser import ParsedDocument

TARGET_CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150


@dataclass
class ChunkInput:
    chunk_id: str
    document_id: str
    title: str
    product: str
    document_type: str
    version: str
    section: str
    page: int
    source_path: str
    checksum: str
    extraction_method: Literal["text", "ocr"]
    text: str


def chunk_document(
    parsed: ParsedDocument,
    *,
    document_id: str,
    product: str,
    document_type: str,
    version: str,
    source_path: str,
) -> list[ChunkInput]:
    """Splits each page's text into bounded, overlapping chunks with a deterministic
    chunk_id (document_id + page + position), so re-ingestion upserts rather than duplicates."""
    chunks = []
    for page in parsed.pages:
        if not page.text:
            continue
        for index, piece in enumerate(_split_text(page.text)):
            chunks.append(
                ChunkInput(
                    chunk_id=_chunk_id(document_id, page.page, index),
                    document_id=document_id,
                    title=parsed.title,
                    product=product,
                    document_type=document_type,
                    version=version,
                    section=page.section,
                    page=page.page,
                    source_path=source_path,
                    checksum=parsed.checksum,
                    extraction_method=page.extraction_method,
                    text=piece,
                )
            )
    return chunks


def _split_text(text: str) -> list[str]:
    if len(text) <= TARGET_CHUNK_SIZE:
        return [text]
    pieces = []
    start = 0
    while start < len(text):
        end = min(start + TARGET_CHUNK_SIZE, len(text))
        pieces.append(text[start:end])
        if end == len(text):
            break
        start = end - CHUNK_OVERLAP
    return pieces


def _chunk_id(document_id: str, page: int, index: int) -> str:
    return hashlib.sha256(f"{document_id}:{page}:{index}".encode()).hexdigest()
