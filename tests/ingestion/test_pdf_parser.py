from pathlib import Path

from knowledge_service.ingestion.pdf_parser import parse_pdf

FIXTURE = str(Path(__file__).parent.parent / "fixtures" / "sample.pdf")


def test_parse_pdf_extracts_text_for_every_page() -> None:
    parsed = parse_pdf(FIXTURE)

    assert len(parsed.pages) == 3
    assert "Product Model" in parsed.pages[0].text
    assert "Rating rules" in parsed.pages[1].text
    assert "Workflows automate" in parsed.pages[2].text


def test_parse_pdf_resolves_section_titles_from_the_outline() -> None:
    parsed = parse_pdf(FIXTURE)

    assert parsed.pages[0].section == "Chapter 1: Policy Configuration Basics"
    assert parsed.pages[1].section == "Chapter 1: Policy Configuration Basics"
    assert parsed.pages[2].section == "Chapter 2: Workflow Configuration"


def test_parse_pdf_reads_the_document_title_from_metadata() -> None:
    parsed = parse_pdf(FIXTURE)

    assert parsed.title == "Sample PolicyCenter Configuration Guide"


def test_parse_pdf_marks_every_page_as_text_extracted() -> None:
    parsed = parse_pdf(FIXTURE)

    assert all(page.extraction_method == "text" for page in parsed.pages)


def test_parse_pdf_computes_a_stable_checksum() -> None:
    first = parse_pdf(FIXTURE)
    second = parse_pdf(FIXTURE)

    assert first.checksum == second.checksum
    assert len(first.checksum) == 64
