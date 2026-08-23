from collections.abc import Awaitable, Callable

from fastapi import Request

from .config.settings import Settings
from .db import check_connection
from .embeddings.client import EmbeddingClient
from .ingestion.jobs import IngestionJobManager
from .llm.client import LLMClient
from .vector_store.store import LexicalSearchStore, VectorStore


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


def get_lexical_search_store(request: Request) -> LexicalSearchStore:
    """Dependency seam for full-text retrieval; production shares the pgvector-backed store."""
    lexical_search_store: LexicalSearchStore = request.app.state.vector_store
    return lexical_search_store


def get_ingestion_job_manager(request: Request) -> IngestionJobManager:
    """Dependency seam for the HTTP ingestion coordinator."""
    job_manager: IngestionJobManager = request.app.state.ingestion_job_manager
    return job_manager


def get_llm_client(request: Request) -> LLMClient:
    """Dependency seam: overridable per environment (real vs. fake provider set on app.state)."""
    llm_client: LLMClient = request.app.state.llm_client
    return llm_client


def get_app_settings(request: Request) -> Settings:
    """Dependency seam for server-owned config (e.g. SYNTHESIS_ENABLED, output token ceiling)
    that requests cannot override."""
    settings: Settings = request.app.state.settings
    return settings
