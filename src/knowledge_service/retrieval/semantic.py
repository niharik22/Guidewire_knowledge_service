import structlog

from ..embeddings.client import EmbeddingClient
from ..embeddings.audit import EmbeddingOperation, embedding_operation
from ..vector_store.store import VectorMatch, VectorStore

logger = structlog.get_logger(__name__)


class SemanticRetriever:
    """Retrieves cited chunks using semantic nearest-neighbour search only."""

    def __init__(self, embedding_client: EmbeddingClient, vector_store: VectorStore) -> None:
        self._embedding_client = embedding_client
        self._vector_store = vector_store

    async def retrieve(
        self,
        question: str,
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]:
        async with embedding_operation(self._embedding_client, EmbeddingOperation.QUERY):
            [question_embedding] = await self._embedding_client.embed([question])
        matches = await self._vector_store.query(
            question_embedding, filters=filters, max_results=max_results
        )
        logger.info(
            "semantic_retrieval_completed",
            result_count=len(matches),
            metadata_filters_applied=bool(filters),
        )
        return matches
