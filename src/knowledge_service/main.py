from fastapi import FastAPI

from .api.health import router as health_router
from .api.query import router as query_router
from .config.settings import get_settings
from .db import create_engine
from .embeddings.factory import build_embedding_client
from .logging import CorrelationIdMiddleware, configure_logging
from .vector_store.pgvector import PgvectorStore


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="Knowledge Service")
    app.state.engine = create_engine(settings.database_url)
    app.state.embedding_client = build_embedding_client(settings)
    app.state.vector_store = PgvectorStore(app.state.engine, dimensions=settings.embedding_dimensions)
    app.add_middleware(CorrelationIdMiddleware)
    app.include_router(health_router)
    app.include_router(query_router)
    return app


app = create_app()
