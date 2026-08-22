import re
from typing import Literal, cast

ExtractionMethod = Literal["text", "ocr"]

_EXTRACTION_METHOD = re.compile(r"<!-- knowledge-service-extraction-method: (text|ocr) -->")
_OCR_TEXT_THRESHOLD = re.compile(r"<!-- knowledge-service-ocr-text-threshold: (\d+) -->")


def render_extraction_method(extraction_method: ExtractionMethod) -> str:
    return f"<!-- knowledge-service-extraction-method: {extraction_method} -->"


def extraction_method_from_line(line: str) -> ExtractionMethod | None:
    match = _EXTRACTION_METHOD.fullmatch(line)
    return cast(ExtractionMethod, match.group(1)) if match else None


def render_ocr_text_threshold(ocr_text_threshold: int) -> str:
    return f"<!-- knowledge-service-ocr-text-threshold: {ocr_text_threshold} -->"


def is_ocr_text_threshold_line(line: str) -> bool:
    return _OCR_TEXT_THRESHOLD.fullmatch(line) is not None


def artifact_text_matches_ocr_text_threshold(artifact_text: str, ocr_text_threshold: int) -> bool:
    for line in artifact_text.splitlines():
        match = _OCR_TEXT_THRESHOLD.fullmatch(line)
        if match:
            return int(match.group(1)) == ocr_text_threshold
    return False
