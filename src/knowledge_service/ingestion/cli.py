import argparse
import asyncio

import structlog

from ..config.settings import get_settings
from ..db import create_engine
from ..embeddings.factory import build_embedding_client
from ..logging import bind_correlation_id, configure_logging
from ..vector_store.pgvector import PgvectorStore
from .pipeline import ingest_pdf

logger = structlog.get_logger(__name__)


async def _run(path: str, product: str, document_type: str) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    bind_correlation_id()

    engine = create_engine(settings.database_url)
    embedding_client = build_embedding_client(settings)
    vector_store = PgvectorStore(engine, dimensions=settings.embedding_dimensions)

    await vector_store.ensure_schema()
    logger.info("ingestion_started", path=path, product=product, document_type=document_type)
    count = await ingest_pdf(
        path,
        product=product,
        document_type=document_type,
        embedding_client=embedding_client,
        vector_store=vector_store,
    )
    logger.info("ingestion_completed", path=path, chunks_written=count)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest a single PDF into the knowledge base.")
    parser.add_argument("path", help="Path to the PDF file")
    parser.add_argument("--product", required=True)
    parser.add_argument("--document-type", required=True)
    args = parser.parse_args()
    asyncio.run(_run(args.path, args.product, args.document_type))


if __name__ == "__main__":
    main()
