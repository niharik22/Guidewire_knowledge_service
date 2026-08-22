from typing import Literal

from knowledge_service.retrieval.confidence import Confidence, assess_retrieval
from knowledge_service.retrieval.mode import SearchMode
from knowledge_service.vector_store.fake import InMemoryVectorStore
from knowledge_service.vector_store.store import VectorMatch, VectorRecord


def _record(
    chunk_id: str,
    *,
    embedding: list[float],
    extraction_method: Literal["text", "ocr"] = "text",
) -> VectorRecord:
    return VectorRecord(
        chunk_id=chunk_id,
        document_id=f"document-{chunk_id}",
        title="Guide",
        product="PolicyCenter",
        document_type="Config",
        version="2026.07.0",
        section="Configuration",
        page=1,
        source_path="guide.md",
        checksum="checksum",
        extraction_method=extraction_method,
        text=f"{chunk_id} text",
        embedding=embedding,
    )


async def test_semantic_confidence_is_high_for_a_strong_well_separated_fake_store_match() -> None:
    store = InMemoryVectorStore()
    await store.upsert(
        [
            _record("top", embedding=[1.0, 0.0]),
            _record("distant", embedding=[0.0, 1.0]),
        ]
    )

    assessment = assess_retrieval(
        await store.query([1.0, 0.0], max_results=2), SearchMode.SEMANTIC
    )

    assert assessment.confidence is Confidence.HIGH
    assert assessment.warnings == []


def test_hybrid_rrf_scores_are_assessed_on_their_own_scale_not_as_cosine_scores() -> None:
    matches = [
        VectorMatch(record=_record("top", embedding=[1.0, 0.0]), score=0.03278),
        VectorMatch(record=_record("other", embedding=[0.0, 1.0]), score=0.01613),
    ]

    assessment = assess_retrieval(matches, SearchMode.HYBRID)

    assert assessment.confidence is Confidence.HIGH


def test_near_tied_hybrid_rrf_results_are_medium_not_low_from_cosine_thresholds() -> None:
    matches = [
        VectorMatch(record=_record("top", embedding=[1.0, 0.0]), score=0.032786),
        VectorMatch(record=_record("near-tie", embedding=[0.0, 1.0]), score=0.032258),
    ]

    assessment = assess_retrieval(matches, SearchMode.HYBRID)

    assert assessment.confidence is Confidence.MEDIUM


def test_ocr_evidence_adds_a_warning_and_conservatively_downgrades_confidence() -> None:
    matches = [
        VectorMatch(
            record=_record("top", embedding=[1.0, 0.0], extraction_method="ocr"), score=1.0
        ),
        VectorMatch(record=_record("distant", embedding=[0.0, 1.0]), score=0.0),
    ]

    assessment = assess_retrieval(matches, SearchMode.SEMANTIC)

    assert assessment.confidence is Confidence.MEDIUM
    assert assessment.warnings == [
        "Some returned evidence was extracted with OCR and may contain recognition errors."
    ]


def test_near_tied_results_are_not_reported_as_high_confidence() -> None:
    matches = [
        VectorMatch(record=_record("top", embedding=[1.0, 0.0]), score=0.95),
        VectorMatch(record=_record("near-tie", embedding=[0.0, 1.0]), score=0.94),
    ]

    assessment = assess_retrieval(matches, SearchMode.SEMANTIC)

    assert assessment.confidence is Confidence.MEDIUM
