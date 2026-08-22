import hashlib
import re
from pathlib import Path
from typing import Literal

from .artifact_format import extraction_method_from_line, is_ocr_text_threshold_line
from .pdf_parser import PageContent, ParsedDocument

_CHECKSUM = re.compile(r"<!-- knowledge-service-checksum: ([0-9a-f]{64}) -->")
_PAGE_HEADING = re.compile(r"## Page (\d+)$")
_HEADING = re.compile(r"#{2,6}\s+(.+)$")


def parse_markdown(path: Path) -> ParsedDocument:
    """Load a canonical Markdown artifact into the document shape used by chunking."""
    text = path.read_text(encoding="utf-8")
    title = path.stem
    checksum = _checksum_from_text(text) or _checksum(path)
    pages: list[PageContent] = []
    page_number = 1
    section = "Untitled"
    extraction_method: Literal["text", "ocr"] = "text"
    page_lines: list[str] = []

    for line in text.splitlines():
        if _CHECKSUM.fullmatch(line):
            continue
        if is_ocr_text_threshold_line(line):
            continue
        if line.startswith("# "):
            title = line[2:].strip() or title
            continue
        page_match = _PAGE_HEADING.fullmatch(line)
        if page_match:
            _append_page(pages, page_number, section, extraction_method, page_lines)
            page_number = int(page_match.group(1))
            section = "Untitled"
            extraction_method = "text"
            page_lines = []
            continue
        parsed_extraction_method = extraction_method_from_line(line)
        if parsed_extraction_method is not None:
            extraction_method = parsed_extraction_method
            continue
        heading_match = _HEADING.fullmatch(line)
        if heading_match:
            section = heading_match.group(1).strip() or section
            continue
        page_lines.append(line)

    _append_page(pages, page_number, section, extraction_method, page_lines)
    return ParsedDocument(title=title, checksum=checksum, pages=pages)


def _append_page(
    pages: list[PageContent],
    page_number: int,
    section: str,
    extraction_method: Literal["text", "ocr"],
    lines: list[str],
) -> None:
    text = "\n".join(lines).strip()
    if text:
        pages.append(
            PageContent(
                page=page_number,
                text=text,
                section=section,
                extraction_method=extraction_method,
            )
        )


def _checksum_from_text(text: str) -> str | None:
    for line in text.splitlines():
        match = _CHECKSUM.fullmatch(line)
        if match:
            return match.group(1)
    return None


def _checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
