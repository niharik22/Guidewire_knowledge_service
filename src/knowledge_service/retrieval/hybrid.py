import asyncio

import structlog

from ..embeddings.client import EmbeddingClient
from ..embeddings.audit import EmbeddingOperation, embedding_operation
from ..vector_store.store import LexicalSearchStore, VectorMatch, VectorStore

logger = structlog.get_logger(__name__)

_RRF_OFFSET = 60


class HybridRetriever:
    """Combines semantic and lexical candidate lists into one cited result list."""

    def __init__(
        self,
        embedding_client: EmbeddingClient,
        semantic_store: VectorStore,
        lexical_store: LexicalSearchStore,
    ) -> None:
        self._embedding_client = embedding_client
        self._semantic_store = semantic_store
        self._lexical_store = lexical_store

    async def retrieve(
        self,
        question: str,
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]:
        async with embedding_operation(self._embedding_client, EmbeddingOperation.QUERY):
            [question_embedding] = await self._embedding_client.embed([question])
        semantic_matches, lexical_matches = await asyncio.gather(
            self._semantic_store.query(
                question_embedding, filters=filters, max_results=max_results
            ),
            self._lexical_store.lexical_query(question, filters=filters, max_results=max_results),
        )
        matches = _fuse(semantic_matches, lexical_matches, max_results=max_results)
        logger.info(
            "hybrid_retrieval_completed",
            semantic_candidate_count=len(semantic_matches),
            lexical_candidate_count=len(lexical_matches),
            result_count=len(matches),
            metadata_filters_applied=bool(filters),
        )
        return matches


def _fuse(
    semantic_matches: list[VectorMatch],
    lexical_matches: list[VectorMatch],
    *,
    max_results: int,
) -> list[VectorMatch]:
    fused: dict[str, tuple[VectorMatch, float]] = {}
    for matches in (semantic_matches, lexical_matches):
        for rank, match in enumerate(matches, start=1):
            existing = fused.get(match.record.chunk_id)
            score = (existing[1] if existing else 0.0) + 1.0 / (_RRF_OFFSET + rank)
            fused[match.record.chunk_id] = (match, score)

    ordered = sorted(fused.values(), key=lambda item: (-item[1], item[0].record.chunk_id))
    return [VectorMatch(record=match.record, score=score) for match, score in ordered[:max_results]]
