"""Derive an auditable confidence assessment from retrieval evidence only."""

from dataclasses import dataclass
from enum import StrEnum

from ..vector_store.store import VectorMatch
from .mode import SearchMode

_SEMANTIC_HIGH_SCORE = 0.80
_SEMANTIC_MEDIUM_SCORE = 0.50
_HYBRID_HIGH_SCORE = 0.030
_HYBRID_MEDIUM_SCORE = 0.016
_HIGH_CONFIDENCE_MIN_RELATIVE_SPREAD = 0.10
_OCR_WARNING = "Some returned evidence was extracted with OCR and may contain recognition errors."


class Confidence(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass(frozen=True)
class RetrievalAssessment:
    confidence: Confidence
    warnings: list[str]


def assess_retrieval(matches: list[VectorMatch], search_mode: SearchMode) -> RetrievalAssessment:
    """Assess ranked retrieval evidence on the score scale of its selected search mode."""
    if not matches:
        return RetrievalAssessment(confidence=Confidence.LOW, warnings=[])

    confidence = _base_confidence(matches, search_mode)
    warnings = []
    if any(match.record.extraction_method == "ocr" for match in matches):
        confidence = _downgrade(confidence)
        warnings.append(_OCR_WARNING)
    return RetrievalAssessment(confidence=confidence, warnings=warnings)


def _base_confidence(matches: list[VectorMatch], search_mode: SearchMode) -> Confidence:
    top_score = matches[0].score
    high_threshold, medium_threshold = _score_thresholds(search_mode)
    if top_score >= high_threshold and _relative_score_spread(matches) >= _HIGH_CONFIDENCE_MIN_RELATIVE_SPREAD:
        return Confidence.HIGH
    if top_score >= medium_threshold:
        return Confidence.MEDIUM
    return Confidence.LOW


def _score_thresholds(search_mode: SearchMode) -> tuple[float, float]:
    if search_mode is SearchMode.HYBRID:
        return _HYBRID_HIGH_SCORE, _HYBRID_MEDIUM_SCORE
    return _SEMANTIC_HIGH_SCORE, _SEMANTIC_MEDIUM_SCORE


def _relative_score_spread(matches: list[VectorMatch]) -> float:
    if len(matches) == 1:
        return 1.0
    top_score = matches[0].score
    if top_score <= 0:
        return 0.0
    return (top_score - matches[1].score) / top_score


def _downgrade(confidence: Confidence) -> Confidence:
    if confidence is Confidence.HIGH:
        return Confidence.MEDIUM
    if confidence is Confidence.MEDIUM:
        return Confidence.LOW
    return Confidence.LOW
