import hashlib
from pathlib import Path

from .artifact_format import (
    artifact_text_matches_ocr_text_threshold,
    render_extraction_method,
    render_ocr_text_threshold,
)
from .pdf_parser import OCR_TEXT_THRESHOLD, ParsedDocument, parse_pdf


def materialize_pdf(
    source_path: Path,
    *,
    product_root: Path,
    canonical_root: Path,
    ocr_text_threshold: int = OCR_TEXT_THRESHOLD,
) -> Path:
    """Extract a PDF once and persist its readable Markdown representation."""
    parsed = parse_pdf(str(source_path), ocr_text_threshold=ocr_text_threshold)
    artifact = canonical_artifact_path(source_path, product_root, canonical_root)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(_render_pdf(parsed, ocr_text_threshold), encoding="utf-8")
    return artifact


def materialize_markdown(
    source_path: Path,
    *,
    product_root: Path,
    canonical_root: Path,
) -> Path:
    """Copy a Markdown source into the canonical-document store with provenance."""
    artifact = canonical_artifact_path(source_path, product_root, canonical_root)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    source_text = source_path.read_text(encoding="utf-8")
    checksum = _checksum(source_path)
    artifact.write_text(
        f"<!-- knowledge-service-checksum: {checksum} -->\n\n{source_text}",
        encoding="utf-8",
    )
    return artifact


def canonical_artifact_path(source_path: Path, product_root: Path, canonical_root: Path) -> Path:
    source = source_path.resolve()
    relative_source = source.relative_to(product_root.resolve())
    artifact_name = (
        relative_source.name
        if relative_source.suffix.lower() == ".md"
        else f"{relative_source.name}.md"
    )
    return canonical_root / product_root.resolve().name / relative_source.parent / artifact_name


def source_checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _render_pdf(parsed: ParsedDocument, ocr_text_threshold: int) -> str:
    lines = [
        f"# {parsed.title}",
        "",
        f"<!-- knowledge-service-checksum: {parsed.checksum} -->",
        "",
        render_ocr_text_threshold(ocr_text_threshold),
        "",
    ]
    for page in parsed.pages:
        lines.extend(
            [
                f"## Page {page.page}",
                "",
                render_extraction_method(page.extraction_method),
                "",
                f"### {page.section}",
                "",
                page.text,
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _checksum(path: Path) -> str:
    return source_checksum(path)


def pdf_artifact_matches_ocr_configuration(path: Path, ocr_text_threshold: int) -> bool:
    """Whether a PDF artifact has provenance from the current OCR configuration."""
    return artifact_text_matches_ocr_text_threshold(
        path.read_text(encoding="utf-8"), ocr_text_threshold
    )
