from typing import Protocol

from ..embeddings.client import EmbeddingClient
from ..vector_store.store import LexicalSearchStore, VectorMatch, VectorStore
from .hybrid import HybridRetriever
from .mode import SearchMode
from .semantic import SemanticRetriever


class Retriever(Protocol):
    async def retrieve(
        self,
        question: str,
        *,
        filters: dict[str, str] | None = None,
        max_results: int = 8,
    ) -> list[VectorMatch]: ...


def build_retriever(
    search_mode: SearchMode,
    embedding_client: EmbeddingClient,
    vector_store: VectorStore,
    lexical_search_store: LexicalSearchStore,
) -> Retriever:
    if search_mode is SearchMode.SEMANTIC:
        return SemanticRetriever(embedding_client, vector_store)
    return HybridRetriever(embedding_client, vector_store, lexical_search_store)
