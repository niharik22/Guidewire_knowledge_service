from collections.abc import Awaitable, Callable

from fastapi import Request

from .db import check_connection
from .embeddings.client import EmbeddingClient
from .vector_store.store import VectorStore


def get_database_check(request: Request) -> Callable[[], Awaitable[bool]]:
    """Dependency seam: tests override this to fake DB reachability without a real database."""
    engine = request.app.state.engine

    async def _check() -> bool:
        return await check_connection(engine)

    return _check


def get_embedding_client(request: Request) -> EmbeddingClient:
    """Dependency seam: overridable per environment (real vs. fake provider set on app.state)."""
    embedding_client: EmbeddingClient = request.app.state.embedding_client
    return embedding_client


def get_vector_store(request: Request) -> VectorStore:
    """Dependency seam: overridable per environment (real vs. fake vector store on app.state)."""
    vector_store: VectorStore = request.app.state.vector_store
    return vector_store
