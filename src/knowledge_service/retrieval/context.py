"""Build bounded, cited evidence windows around ranked retrieval anchors.

This module is intentionally independent of an LLM. Ticket 12 supplies the adapter that
turns its ``EvidenceContext`` into a synthesis prompt; the LLM never receives a store.
"""

from collections import defaultdict
from dataclasses import dataclass

import structlog

from ..vector_store.store import VectorMatch, VectorRecord, VectorStore

DEFAULT_MAX_NEIGHBORS_PER_ANCHOR = 2
DEFAULT_MAX_NEIGHBOR_CHARACTERS_PER_ANCHOR = 1_600
DEFAULT_MAX_EVIDENCE_CHARACTERS = 12_000

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class EvidenceChunk:
    """A cited chunk included in synthesis evidence; ``text`` can omit repeated overlap."""

    record: VectorRecord
    text: str


@dataclass(frozen=True)
class EvidenceWindow:
    """Chunks in deterministic source order from one document page and section."""

    document_id: str
    page: int
    section: str
    chunks: list[EvidenceChunk]


@dataclass(frozen=True)
class EvidenceContext:
    """Internal synthesis evidence, kept distinct from the public ranked anchor matches."""

    anchors: list[VectorMatch]
    windows: list[EvidenceWindow]

    @property
    def character_count(self) -> int:
        return sum(len(chunk.text) for window in self.windows for chunk in window.chunks)


@dataclass(frozen=True)
class _SourceGroup:
    document_id: str
    page: int
    section: str


class EvidenceContextBuilder:
    """Prepares a bounded evidence context through the existing VectorStore seam.

    ``prepare`` preserves all ranked anchors separately and returns only source-adjacent,
    same-page/section neighbours. It is deliberately the one public operation callers need.
    """

    def __init__(
        self,
        vector_store: VectorStore,
        *,
        max_neighbors_per_anchor: int = DEFAULT_MAX_NEIGHBORS_PER_ANCHOR,
        max_neighbor_characters_per_anchor: int = DEFAULT_MAX_NEIGHBOR_CHARACTERS_PER_ANCHOR,
        max_total_characters: int = DEFAULT_MAX_EVIDENCE_CHARACTERS,
    ) -> None:
        if max_neighbors_per_anchor < 0:
            raise ValueError("max_neighbors_per_anchor must be non-negative")
        if max_neighbor_characters_per_anchor < 0:
            raise ValueError("max_neighbor_characters_per_anchor must be non-negative")
        if max_total_characters < 0:
            raise ValueError("max_total_characters must be non-negative")
        self._vector_store = vector_store
        self._max_neighbors_per_anchor = max_neighbors_per_anchor
        self._max_neighbor_characters_per_anchor = max_neighbor_characters_per_anchor
        self._max_total_characters = max_total_characters

    async def prepare(self, anchors: list[VectorMatch]) -> EvidenceContext:
        """Return source-ordered cited windows without changing the ranked anchor list."""
        records_by_document = await self._records_by_document(anchors)
        records_by_id = {
            record.chunk_id: record
            for records in records_by_document.values()
            for record in records
        }
        grouped_records, locations = _source_locations(records_by_document)
        selected_limits, remaining = _select_anchors(anchors, self._max_total_characters)

        for anchor in anchors:
            location = locations.get(anchor.record.chunk_id)
            if location is None:
                continue
            group, anchor_position = location
            candidates = _neighbour_candidates(
                grouped_records[group], anchor_position, self._max_neighbors_per_anchor
            )
            per_anchor_characters = 0
            for candidate in candidates:
                candidate_characters = len(candidate.text)
                if (
                    per_anchor_characters + candidate_characters
                    > self._max_neighbor_characters_per_anchor
                ):
                    continue
                if candidate.chunk_id not in selected_limits:
                    if candidate_characters > remaining:
                        continue
                    selected_limits[candidate.chunk_id] = candidate_characters
                    remaining -= candidate_characters
                per_anchor_characters += candidate_characters

        windows = _build_windows(grouped_records, selected_limits, records_by_id)
        logger.info(
            "evidence_context_prepared",
            anchor_count=len(anchors),
            evidence_window_count=len(windows),
            evidence_chunk_count=sum(len(window.chunks) for window in windows),
            evidence_character_count=sum(
                len(chunk.text) for window in windows for chunk in window.chunks
            ),
            max_total_characters=self._max_total_characters,
        )
        return EvidenceContext(anchors=anchors, windows=windows)

    async def _records_by_document(
        self, anchors: list[VectorMatch]
    ) -> dict[str, list[VectorRecord]]:
        document_ids = {anchor.record.document_id for anchor in anchors}
        return {
            document_id: await self._vector_store.document_records(document_id)
            for document_id in sorted(document_ids)
        }


def _source_locations(
    records_by_document: dict[str, list[VectorRecord]],
) -> tuple[dict[_SourceGroup, list[VectorRecord]], dict[str, tuple[_SourceGroup, int]]]:
    groups: dict[_SourceGroup, list[VectorRecord]] = defaultdict(list)
    for records in records_by_document.values():
        for record in records:
            if record.chunk_index is not None:
                groups[_SourceGroup(record.document_id, record.page, record.section)].append(record)
    locations: dict[str, tuple[_SourceGroup, int]] = {}
    for group, records in groups.items():
        records.sort(key=lambda record: (record.chunk_index or 0, record.chunk_id))
        for index, record in enumerate(records):
            locations[record.chunk_id] = (group, index)
    return dict(groups), locations


def _select_anchors(
    anchors: list[VectorMatch], max_total_characters: int
) -> tuple[dict[str, int], int]:
    selected_limits: dict[str, int] = {}
    remaining = max_total_characters
    for anchor in anchors:
        if anchor.record.chunk_id in selected_limits:
            continue
        anchor_characters = len(anchor.record.text)
        if remaining == 0:
            break
        selected_limits[anchor.record.chunk_id] = min(anchor_characters, remaining)
        remaining -= selected_limits[anchor.record.chunk_id]
    return selected_limits, remaining


def _neighbour_candidates(
    records: list[VectorRecord], anchor_position: int, max_neighbors: int
) -> list[VectorRecord]:
    if max_neighbors == 0:
        return []
    candidates: list[VectorRecord] = []
    for distance in range(1, len(records)):
        for position in (anchor_position - distance, anchor_position + distance):
            if 0 <= position < len(records):
                candidates.append(records[position])
                if len(candidates) == max_neighbors:
                    return candidates
    return candidates


def _build_windows(
    grouped_records: dict[_SourceGroup, list[VectorRecord]],
    selected_limits: dict[str, int],
    records_by_id: dict[str, VectorRecord],
) -> list[EvidenceWindow]:
    windows: list[EvidenceWindow] = []
    seen_ids: set[str] = set()
    for group in sorted(grouped_records, key=lambda item: (item.document_id, item.page, item.section)):
        selected_records = [
            record for record in grouped_records[group] if record.chunk_id in selected_limits
        ]
        if selected_records:
            windows.append(_window(group, selected_records, selected_limits))
            seen_ids.update(record.chunk_id for record in selected_records)
    for chunk_id in sorted(set(selected_limits) - seen_ids):
        record = records_by_id.get(chunk_id)
        if record is not None:
            group = _SourceGroup(record.document_id, record.page, record.section)
            windows.append(_window(group, [record], selected_limits))
    return windows


def _window(
    group: _SourceGroup, records: list[VectorRecord], selected_limits: dict[str, int]
) -> EvidenceWindow:
    chunks: list[EvidenceChunk] = []
    previous_text = ""
    for record in records:
        bounded_text = _truncate(record.text, selected_limits[record.chunk_id])
        text = _remove_repeated_overlap(previous_text, bounded_text)
        chunks.append(EvidenceChunk(record=record, text=text))
        previous_text = bounded_text
    return EvidenceWindow(
        document_id=group.document_id,
        page=group.page,
        section=group.section,
        chunks=chunks,
    )


def _remove_repeated_overlap(previous_text: str, text: str) -> str:
    max_overlap = min(len(previous_text), len(text))
    for overlap in range(max_overlap, 0, -1):
        if previous_text.endswith(text[:overlap]):
            return text[overlap:].lstrip()
    return text


def _truncate(text: str, character_limit: int) -> str:
    if len(text) <= character_limit:
        return text
    if character_limit == 1:
        return "…"
    return f"{text[: character_limit - 1].rstrip()}…"
