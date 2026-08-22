from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api.health import router as health_router
from .api.query import router as query_router
from .config.settings import get_settings
from .db import create_engine
from .embeddings.factory import build_embedding_client
from .embeddings.space import active_embedding_space
from .logging import CorrelationIdMiddleware, configure_logging
from .vector_store.pgvector import PgvectorStore


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    await app.state.vector_store.ensure_schema()
    yield
    await app.state.engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="Knowledge Service", lifespan=_lifespan)
    app.state.engine = create_engine(settings.database_url)
    app.state.embedding_client = build_embedding_client(settings)
    embedding_space = active_embedding_space(settings)
    app.state.embedding_space = embedding_space
    app.state.vector_store = PgvectorStore(
        app.state.engine,
        dimensions=embedding_space.dimensions,
        table_name=embedding_space.table_name,
    )
    app.add_middleware(CorrelationIdMiddleware)
    app.include_router(health_router)
    app.include_router(query_router)
    return app


app = create_app()
