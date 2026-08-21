import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

import pymupdf


@dataclass
class PageContent:
    page: int
    text: str
    section: str
    extraction_method: Literal["text", "ocr"]


@dataclass
class ParsedDocument:
    title: str
    checksum: str
    pages: list[PageContent]


def parse_pdf(path: str) -> ParsedDocument:
    """Extracts per-page text from a PDF's real text layer, using its outline/bookmarks
    (where present) to resolve each page's section title."""
    document = pymupdf.open(path)
    try:
        toc = document.get_toc(simple=True)  # [[level, title, page (1-indexed)], ...]
        title = _document_title(document, path)
        pages = [
            PageContent(
                page=page_number,
                text=document[page_number - 1].get_text().strip(),
                section=_section_for_page(toc, page_number),
                extraction_method="text",
            )
            for page_number in range(1, document.page_count + 1)
        ]
    finally:
        document.close()
    return ParsedDocument(title=title, checksum=_checksum(path), pages=pages)


def _document_title(document: pymupdf.Document, path: str) -> str:
    meta_title = (document.metadata or {}).get("title", "") or ""
    if meta_title.strip():
        return meta_title.strip()
    return Path(path).stem


def _section_for_page(toc: list[list[object]], page_number: int) -> str:
    section = ""
    for _level, heading_title, heading_page in toc:
        if cast(int, heading_page) <= page_number:
            section = str(heading_title)
        else:
            break
    return section or "Untitled"


def _checksum(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()
