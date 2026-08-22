import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

import pymupdf
import structlog


OCR_TEXT_THRESHOLD = 40
OCR_DPI = 300

logger = structlog.get_logger(__name__)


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


def parse_pdf(path: str, *, ocr_text_threshold: int = OCR_TEXT_THRESHOLD) -> ParsedDocument:
    """Extracts per-page text from a PDF's real text layer, using its outline/bookmarks
    (where present) to resolve each page's section title.

    Sparse pages are OCR'd with Tesseract so scanned pages are not silently lost.
    """
    if ocr_text_threshold < 0:
        raise ValueError("ocr_text_threshold must be non-negative")
    document = pymupdf.open(path)
    try:
        toc = document.get_toc(simple=True)  # [[level, title, page (1-indexed)], ...]
        title = _document_title(document, path)
        pages = []
        for page_number in range(1, document.page_count + 1):
            extracted_text, extraction_method = _extract_page_text(
                document[page_number - 1], ocr_text_threshold, path
            )
            pages.append(
                PageContent(
                    page=page_number,
                    text=extracted_text,
                    section=_section_for_page(toc, page_number),
                    extraction_method=extraction_method,
                )
            )
    finally:
        document.close()
    return ParsedDocument(title=title, checksum=_checksum(path), pages=pages)


def _extract_page_text(
    page: pymupdf.Page, ocr_text_threshold: int, source_path: str
) -> tuple[str, Literal["text", "ocr"]]:
    text = page.get_text().strip()
    if len(text) >= ocr_text_threshold:
        return text, "text"

    try:
        text_page = page.get_textpage_ocr(language="eng", dpi=OCR_DPI, full=True)
    except RuntimeError as error:
        raise RuntimeError(
            "OCR failed. Install Tesseract and make its tessdata directory available to PyMuPDF."
        ) from error
    ocr_text = page.get_text(textpage=text_page).strip()
    if not ocr_text:
        logger.warning("ocr_no_text", source_path=source_path, page=page.number + 1)
    return ocr_text, "ocr"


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
