from knowledge_service.ingestion.chunker import chunk_document
from knowledge_service.ingestion.pdf_parser import PageContent, ParsedDocument


def _parsed(pages: list[PageContent]) -> ParsedDocument:
    return ParsedDocument(title="Test Doc", checksum="abc123", pages=pages)


def test_chunk_document_produces_one_chunk_per_short_page() -> None:
    parsed = _parsed(
        [
            PageContent(page=1, text="short page one", section="Intro", extraction_method="text"),
            PageContent(page=2, text="short page two", section="Intro", extraction_method="text"),
        ]
    )

    chunks = chunk_document(
        parsed,
        document_id="doc-1",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        source_path="/corpus/doc.pdf",
    )

    assert [c.page for c in chunks] == [1, 2]
    assert [c.text for c in chunks] == ["short page one", "short page two"]


def test_chunk_document_carries_full_citation_metadata() -> None:
    parsed = _parsed(
        [PageContent(page=1, text="content", section="Intro", extraction_method="text")]
    )

    [chunk] = chunk_document(
        parsed,
        document_id="doc-1",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        source_path="/corpus/doc.pdf",
    )

    assert chunk.document_id == "doc-1"
    assert chunk.title == "Test Doc"
    assert chunk.product == "PolicyCenter"
    assert chunk.document_type == "Config"
    assert chunk.version == "unknown"
    assert chunk.section == "Intro"
    assert chunk.page == 1
    assert chunk.source_path == "/corpus/doc.pdf"
    assert chunk.checksum == "abc123"
    assert chunk.extraction_method == "text"
    assert chunk.chunk_id


def test_chunk_document_splits_long_pages_with_overlap() -> None:
    long_text = "word " * 400  # well above the 1000-char target size
    parsed = _parsed(
        [PageContent(page=1, text=long_text, section="Intro", extraction_method="text")]
    )

    chunks = chunk_document(
        parsed,
        document_id="doc-1",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        source_path="/corpus/doc.pdf",
    )

    assert len(chunks) > 1
    assert all(chunk.page == 1 for chunk in chunks)
    # consecutive chunks overlap: the tail of one reappears at the head of the next
    assert chunks[0].text[-100:] in chunks[1].text


def test_chunk_document_respects_a_utf8_byte_limit() -> None:
    parsed = _parsed(
        [PageContent(page=1, text="\u00e9" * 500, section="Intro", extraction_method="text")]
    )

    chunks = chunk_document(
        parsed,
        document_id="doc-1",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        source_path="/corpus/doc.pdf",
        max_chunk_bytes=400,
    )

    assert len(chunks) > 1
    assert all(len(chunk.text.encode("utf-8")) <= 400 for chunk in chunks)


def test_chunk_document_skips_empty_pages() -> None:
    parsed = _parsed(
        [
            PageContent(page=1, text="", section="Intro", extraction_method="text"),
            PageContent(page=2, text="has content", section="Intro", extraction_method="text"),
        ]
    )

    chunks = chunk_document(
        parsed,
        document_id="doc-1",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        source_path="/corpus/doc.pdf",
    )

    assert [c.page for c in chunks] == [2]


def test_chunk_document_generates_deterministic_ids_across_runs() -> None:
    parsed = _parsed(
        [PageContent(page=1, text="content", section="Intro", extraction_method="text")]
    )

    first = chunk_document(
        parsed,
        document_id="doc-1",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        source_path="/corpus/doc.pdf",
    )
    second = chunk_document(
        parsed,
        document_id="doc-1",
        product="PolicyCenter",
        document_type="Config",
        version="unknown",
        source_path="/corpus/doc.pdf",
    )

    assert first[0].chunk_id == second[0].chunk_id
