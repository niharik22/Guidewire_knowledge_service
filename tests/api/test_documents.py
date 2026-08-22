import asyncio
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from knowledge_service.dependencies import get_ingestion_job_manager
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.ingestion.jobs import IngestionJob, IngestionJobManager
from knowledge_service.ingestion.pipeline import IngestionSummary, ingest_product_root
from knowledge_service.main import create_app
from knowledge_service.vector_store.fake import InMemoryVectorStore


class RecordingJobManager:
    def __init__(self) -> None:
        self.products: list[str] = []

    def accept(self, product: str) -> IngestionJob:
        self.products.append(product)
        return IngestionJob(
            product=product,
            status="accepted",
            job_id="job-123",
            documents_queued=3,
        )


class BlockingRunner:
    def __init__(self) -> None:
        self.started: list[str] = []
        self.release = asyncio.Event()
        self.second_run_started = asyncio.Event()

    async def __call__(self, product_root: Path) -> IngestionSummary:
        self.started.append(product_root.name)
        if len(self.started) == 2:
            self.second_run_started.set()
        await self.release.wait()
        return IngestionSummary(documents_ingested=1, chunks_written=1)


async def test_documents_endpoint_returns_an_immediate_job_acknowledgement() -> None:
    manager = RecordingJobManager()
    app = create_app()
    app.dependency_overrides[get_ingestion_job_manager] = lambda: manager

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/v1/knowledge/documents", json={"product": "PolicyCenter"})

    assert response.status_code == 202
    assert response.json() == {
        "product": "PolicyCenter",
        "status": "accepted",
        "job_id": "job-123",
        "documents_queued": 3,
    }
    assert manager.products == ["PolicyCenter"]


async def test_same_product_jobs_are_serialized_without_blocking_acknowledgements(
    tmp_path: Path,
) -> None:
    product_root = tmp_path / "GuidewireCloudDocs" / "PolicyCenter"
    source = product_root / "Config" / "guide.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Guide\n\nConfiguration guidance.\n")
    runner = BlockingRunner()
    manager = IngestionJobManager(
        documents_root=product_root.parent,
        document_type_mapping={"Config": "Config"},
        run_product_ingestion=runner,
    )

    first = manager.accept("PolicyCenter")
    second = manager.accept("PolicyCenter")
    await asyncio.sleep(0)

    assert first.status == second.status == "accepted"
    assert first.documents_queued == second.documents_queued == 1
    assert first.job_id != second.job_id
    assert runner.started == ["PolicyCenter"]

    runner.release.set()
    await runner.second_run_started.wait()
    await manager.shutdown()


async def test_documents_endpoint_runs_the_same_pipeline_used_by_cli(tmp_path: Path) -> None:
    product_root = tmp_path / "GuidewireCloudDocs" / "PolicyCenter"
    source = product_root / "Config" / "guide.md"
    source.parent.mkdir(parents=True)
    source.write_text("# Guide\n\nConfiguration guidance.\n")
    canonical_root = tmp_path / "canonical-documents"
    embedding_client = FakeEmbeddingClient()
    vector_store = InMemoryVectorStore()
    completed = asyncio.Event()

    async def run_pipeline(root: Path) -> IngestionSummary:
        summary = await ingest_product_root(
            root,
            canonical_root=canonical_root,
            document_type_mapping={"Config": "Config"},
            embedding_client=embedding_client,
            vector_store=vector_store,
        )
        completed.set()
        return summary

    app = create_app()
    app.state.embedding_client = embedding_client
    app.state.vector_store = vector_store
    app.state.ingestion_job_manager = IngestionJobManager(
        documents_root=product_root.parent,
        document_type_mapping={"Config": "Config"},
        run_product_ingestion=run_pipeline,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/v1/knowledge/documents", json={"product": "PolicyCenter"})
        await completed.wait()
        query = await client.post(
            "/v1/knowledge/query",
            json={"question": "Configuration guidance.", "include_answer": False},
        )

    assert response.status_code == 202
    assert response.json()["documents_queued"] == 1
    assert query.status_code == 200
    assert [result["text"] for result in query.json()["results"]] == ["Configuration guidance."]
