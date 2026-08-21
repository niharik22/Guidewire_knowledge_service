from pathlib import Path

from knowledge_service.ingestion.canonical_documents import (
    canonical_artifact_path,
    materialize_markdown,
    materialize_pdf,
)
from knowledge_service.ingestion.markdown_parser import parse_markdown

FIXTURE = Path(__file__).parent.parent / "fixtures" / "sample.pdf"


def test_materialize_pdf_writes_a_readable_artifact_outside_the_raw_corpus(tmp_path: Path) -> None:
    raw_bytes = FIXTURE.read_bytes()

    artifact = materialize_pdf(
        FIXTURE,
        product_root=FIXTURE.parent,
        canonical_root=tmp_path / "canonical-documents",
    )

    assert artifact == tmp_path / "canonical-documents" / "fixtures" / "sample.pdf.md"
    assert artifact.is_file()
    assert FIXTURE.read_bytes() == raw_bytes

    parsed = parse_markdown(artifact)

    assert parsed.title == "Sample PolicyCenter Configuration Guide"
    assert parsed.checksum
    assert [page.page for page in parsed.pages] == [1, 2, 3]
    assert parsed.pages[0].section == "Chapter 1: Policy Configuration Basics"
    assert "Product Model" in parsed.pages[0].text


def test_materialize_markdown_preserves_a_readable_source_as_an_artifact(tmp_path: Path) -> None:
    product_root = tmp_path / "raw" / "PolicyCenter"
    source = product_root / "Config" / "Schema Editor" / "guide.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Schema Editor\n\n## Extensions\n\nUse an extension bundle.\n")

    artifact = materialize_markdown(
        source,
        product_root=product_root,
        canonical_root=tmp_path / "canonical-documents",
    )

    assert artifact == (
        tmp_path / "canonical-documents" / "PolicyCenter" / "Config" / "Schema Editor" / "guide.md"
    )
    assert source.read_text() in artifact.read_text()

    parsed = parse_markdown(artifact)

    assert parsed.title == "Schema Editor"
    assert parsed.pages[0].section == "Extensions"
    assert parsed.pages[0].text == "Use an extension bundle."


def test_canonical_paths_are_isolated_by_product(tmp_path: Path) -> None:
    canonical_root = tmp_path / "canonical-documents"
    policy_root = tmp_path / "PolicyCenter"
    claim_root = tmp_path / "ClaimCenter"

    policy_artifact = canonical_artifact_path(
        policy_root / "Config" / "guide.pdf", policy_root, canonical_root
    )
    claim_artifact = canonical_artifact_path(
        claim_root / "Config" / "guide.pdf", claim_root, canonical_root
    )

    assert policy_artifact == canonical_root / "PolicyCenter" / "Config" / "guide.pdf.md"
    assert claim_artifact == canonical_root / "ClaimCenter" / "Config" / "guide.pdf.md"
