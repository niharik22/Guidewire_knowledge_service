import re
from pathlib import Path

from .pdf_parser import ParsedDocument


_RELEASE_LINE = re.compile(
    r"^(?:Product\s+)?Release:\s*(20\d{2}\.\d{2}(?:\.\d+)?)\b", re.MULTILINE
)
_VERSION = re.compile(r"(?<!\d)(20\d{2}\.\d{2}(?:\.\d+)?)(?!\d)")


def extract_version(document: ParsedDocument, source_path: Path) -> str:
    """Return the explicit release stated by a document, or ``unknown``."""
    content = "\n".join(page.text for page in document.pages)
    match = _RELEASE_LINE.search(content)
    if match is not None:
        return match.group(1)
    title_match = _VERSION.search(document.title)
    if title_match is not None:
        return title_match.group(1)
    filename_match = _VERSION.search(source_path.stem)
    return filename_match.group(1) if filename_match is not None else "unknown"
