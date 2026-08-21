import hashlib
from pathlib import Path

from .pdf_parser import ParsedDocument, parse_pdf


def materialize_pdf(
    source_path: Path,
    *,
    product_root: Path,
    canonical_root: Path,
) -> Path:
    """Extract a PDF once and persist its readable Markdown representation."""
    parsed = parse_pdf(str(source_path))
    artifact = canonical_artifact_path(source_path, product_root, canonical_root)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(_render_pdf(parsed), encoding="utf-8")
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


def _render_pdf(parsed: ParsedDocument) -> str:
    lines = [
        f"# {parsed.title}",
        "",
        f"<!-- knowledge-service-checksum: {parsed.checksum} -->",
        "",
    ]
    for page in parsed.pages:
        lines.extend(
            [
                f"## Page {page.page}",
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
