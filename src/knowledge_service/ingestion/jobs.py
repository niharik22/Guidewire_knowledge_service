"""In-process coordination for operator-triggered product ingestion jobs."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import uuid4

import structlog

from ..logging import bind_correlation_id, get_correlation_id
from .crawler import discover_documents
from .pipeline import IngestionSummary

logger = structlog.get_logger(__name__)

ProductIngestionRunner = Callable[[Path], Awaitable[IngestionSummary]]


class InvalidProductError(ValueError):
    """Raised when an HTTP product value is not a direct corpus child directory."""


class ProductNotFoundError(FileNotFoundError):
    """Raised when an accepted product name has no configured corpus directory."""


@dataclass(frozen=True)
class IngestionJob:
    product: str
    status: Literal["accepted"]
    job_id: str
    documents_queued: int | None


class IngestionJobManager:
    """Accept jobs immediately and serialize ingestion work per product.

    Jobs intentionally live only in this process because the HTTP contract has no status
    endpoint yet. A per-product lock prevents concurrent re-ingestion from racing on the
    same documents while allowing separate product corpora to ingest independently.
    """

    def __init__(
        self,
        *,
        documents_root: Path,
        document_type_mapping: dict[str, str],
        run_product_ingestion: ProductIngestionRunner,
    ) -> None:
        self._documents_root = documents_root.resolve()
        self._document_type_mapping = document_type_mapping
        self._run_product_ingestion = run_product_ingestion
        self._product_locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    def accept(self, product: str) -> IngestionJob:
        product_root = self._product_root(product)
        job = IngestionJob(
            product=product,
            status="accepted",
            job_id=str(uuid4()),
            documents_queued=None,
        )
        task = asyncio.create_task(self._run(job, product_root), name=f"ingestion-{job.job_id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        logger.info(
            "ingestion_job_accepted",
            job_id=job.job_id,
            product=job.product,
            documents_queued=job.documents_queued,
        )
        return job

    async def shutdown(self) -> None:
        """Cancel any in-flight jobs before the application disposes shared resources."""
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _product_root(self, product: str) -> Path:
        if not product or Path(product).name != product:
            raise InvalidProductError("product must name one direct corpus directory")
        product_root = (self._documents_root / product).resolve()
        if product_root.parent != self._documents_root:
            raise InvalidProductError("product must name one direct corpus directory")
        if not product_root.is_dir():
            raise ProductNotFoundError(product)
        return product_root

    async def _run(self, job: IngestionJob, product_root: Path) -> None:
        bind_correlation_id(get_correlation_id())
        lock = self._product_locks.setdefault(job.product, asyncio.Lock())
        try:
            async with lock:
                documents_queued = len(
                    await asyncio.to_thread(
                        discover_documents,
                        product_root,
                        document_type_mapping=self._document_type_mapping,
                    )
                )
                logger.info(
                    "ingestion_job_preflight_completed",
                    job_id=job.job_id,
                    product=job.product,
                    documents_queued=documents_queued,
                )
                logger.info("ingestion_job_started", job_id=job.job_id, product=job.product)
                await self._run_product_ingestion(product_root)
        except asyncio.CancelledError:
            logger.info("ingestion_job_cancelled", job_id=job.job_id, product=job.product)
            raise
        except Exception:
            logger.exception("ingestion_job_failed", job_id=job.job_id, product=job.product)
        else:
            logger.info("ingestion_job_completed", job_id=job.job_id, product=job.product)
