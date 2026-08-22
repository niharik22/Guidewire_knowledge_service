import argparse
import asyncio
from pathlib import Path

import structlog

from ..config.settings import get_settings
from ..db import create_engine
from ..embeddings.factory import build_embedding_client
from ..embeddings.audit import build_embedding_usage_auditor
from ..embeddings.space import active_embedding_space
from ..embeddings.usage_store import PgEmbeddingUsageStore
from ..logging import bind_correlation_id, configure_logging
from ..vector_store.pgvector import PgvectorStore
from .pipeline import ingest_product_root, materialize_product_root

logger = structlog.get_logger(__name__)


async def _run(
    product_root: str,
    canonical_root: str | None,
    reuse_existing_artifacts: bool,
    materialize_only: bool,
) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    bind_correlation_id()

    root = Path(product_root)
    artifact_root = Path(canonical_root or settings.canonical_documents_root)
    if materialize_only:
        documents = materialize_product_root(
            root,
            canonical_root=artifact_root,
            document_type_mapping=settings.document_type_mapping,
            reuse_existing_artifacts=reuse_existing_artifacts,
            ocr_text_threshold=settings.ocr_text_threshold,
        )
        logger.info(
            "canonicalization_completed",
            product_root=str(root),
            documents_materialized=len(documents),
        )
        return

    engine = create_engine(settings.database_url)
    usage_store = PgEmbeddingUsageStore(engine)
    embedding_client = build_embedding_usage_auditor(
        settings, build_embedding_client(settings), usage_store
    )
    embedding_space = active_embedding_space(settings)
    vector_store = PgvectorStore(
        engine,
        dimensions=embedding_space.dimensions,
        table_name=embedding_space.table_name,
    )

    await vector_store.ensure_schema()
    await usage_store.ensure_schema()
    logger.info(
        "ingestion_started",
        product_root=str(root),
        canonical_root=str(artifact_root),
        embedding_table=embedding_space.table_name,
    )
    summary = await ingest_product_root(
        root,
        canonical_root=artifact_root,
        document_type_mapping=settings.document_type_mapping,
        reuse_existing_artifacts=reuse_existing_artifacts,
        ocr_text_threshold=settings.ocr_text_threshold,
        embedding_client=embedding_client,
        vector_store=vector_store,
    )
    logger.info(
        "ingestion_completed",
        product_root=str(root),
        documents_ingested=summary.documents_ingested,
        chunks_written=summary.chunks_written,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest one product documentation root.")
    parser.add_argument("product_root", help="Path to the product corpus root")
    parser.add_argument(
        "--canonical-root",
        help="Directory for generated canonical Markdown (default: CANONICAL_DOCUMENTS_ROOT)",
    )
    parser.add_argument(
        "--reuse-existing-artifacts",
        action="store_true",
        help="Re-embed existing canonical Markdown without reading raw document contents",
    )
    parser.add_argument(
        "--materialize-only",
        action="store_true",
        help="Create canonical Markdown artifacts only; do not embed or write vectors",
    )
    args = parser.parse_args()
    asyncio.run(
        _run(
            args.product_root,
            args.canonical_root,
            args.reuse_existing_artifacts,
            args.materialize_only,
        )
    )


if __name__ == "__main__":
    main()
