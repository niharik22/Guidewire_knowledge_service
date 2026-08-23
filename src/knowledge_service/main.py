from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from .api.demo import configure_demo_static_assets, router as demo_router
from .api.documents import router as documents_router
from .api.health import router as health_router
from .api.query import router as query_router
from .config.settings import get_settings
from .db import create_engine
from .embeddings.factory import build_embedding_client
from .embeddings.audit import build_embedding_usage_auditor
from .embeddings.space import active_embedding_space
from .embeddings.usage_store import PgEmbeddingUsageStore
from .ingestion.jobs import IngestionJobManager
from .ingestion.pipeline import IngestionSummary, ingest_product_root
from .llm.factory import build_llm_client
from .llm.audit import GenerationRateCard, build_generation_usage_auditor
from .logging import CorrelationIdMiddleware, configure_logging
from .vector_store.pgvector import PgvectorStore


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    await app.state.vector_store.ensure_schema()
    await app.state.embedding_usage_store.ensure_schema()
    yield
    await app.state.ingestion_job_manager.shutdown()
    await app.state.engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="Knowledge Service", lifespan=_lifespan)
    app.state.settings = settings
    generation_rate_card = (
        GenerationRateCard(
            version=settings.generation_rate_card_version,
            input_cost_per_million_tokens_usd=settings.generation_input_cost_per_million_tokens_usd,
            output_cost_per_million_tokens_usd=settings.generation_output_cost_per_million_tokens_usd,
        )
        if (
            settings.generation_rate_card_version is not None
            and settings.generation_input_cost_per_million_tokens_usd is not None
            and settings.generation_output_cost_per_million_tokens_usd is not None
        )
        else None
    )
    app.state.llm_client = build_generation_usage_auditor(
        build_llm_client(settings),
        timeout_seconds=settings.synthesis_timeout_seconds,
        limits_enabled=settings.generation_limits_enabled,
        rate_card=generation_rate_card,
        max_estimated_cost_usd=settings.generation_max_estimated_cost_usd,
    )
    app.state.engine = create_engine(settings.database_url)
    app.state.embedding_usage_store = PgEmbeddingUsageStore(app.state.engine)
    app.state.embedding_client = build_embedding_usage_auditor(
        settings,
        build_embedding_client(settings),
        app.state.embedding_usage_store,
    )
    embedding_space = active_embedding_space(settings)
    app.state.embedding_space = embedding_space
    app.state.vector_store = PgvectorStore(
        app.state.engine,
        dimensions=embedding_space.dimensions,
        table_name=embedding_space.table_name,
    )

    async def _ingest_product(product_root: Path) -> IngestionSummary:
        return await ingest_product_root(
            product_root,
            canonical_root=Path(settings.canonical_documents_root),
            document_type_mapping=settings.document_type_mapping,
            ocr_text_threshold=settings.ocr_text_threshold,
            embedding_client=app.state.embedding_client,
            vector_store=app.state.vector_store,
        )

    app.state.ingestion_job_manager = IngestionJobManager(
        documents_root=Path(settings.documents_root),
        document_type_mapping=settings.document_type_mapping,
        run_product_ingestion=_ingest_product,
    )
    app.add_middleware(CorrelationIdMiddleware)
    app.include_router(documents_router)
    app.include_router(health_router)
    app.include_router(query_router)
    app.include_router(demo_router)
    configure_demo_static_assets(app)
    return app


app = create_app()
