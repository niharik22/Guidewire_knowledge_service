from decimal import Decimal
from pathlib import Path

import pytest
import structlog
import httpx2
from openai import RateLimitError

from knowledge_service.embeddings.audit import (
    EmbeddingRateCard,
    EmbeddingLimitExceededError,
    EmbeddingOperation,
    EmbeddingUsageAuditor,
)
from knowledge_service.embeddings.client import EmbeddingResult, EmbeddingUsage
from knowledge_service.embeddings.fake import FakeEmbeddingClient
from knowledge_service.embeddings.usage_store import InMemoryEmbeddingUsageStore
from knowledge_service.ingestion.pipeline import ingest_pdf
from knowledge_service.vector_store.fake import InMemoryVectorStore

FIXTURE = "tests/fixtures/sample.pdf"


class ReportedUsageProvider:
    max_input_bytes: int | None = None
    max_inputs_per_request = 128

    def __init__(self) -> None:
        self.calls = 0

    @property
    def provider(self) -> str:
        return "openrouter"

    @property
    def model(self) -> str:
        return "example/embed-v1"

    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult:
        self.calls += 1
        return EmbeddingResult(
            embeddings=[[1.0] for _ in texts],
            usage=EmbeddingUsage(
                provider="openrouter",
                model="example/embed-v1",
                input_count=len(texts),
                input_tokens=17,
                billed_cost_usd=Decimal("0.00042"),
            ),
        )


class MissingUsageProvider:
    max_input_bytes: int | None = None
    max_inputs_per_request = 128

    @property
    def provider(self) -> str:
        return "provider-without-usage"

    @property
    def model(self) -> str:
        return "model-without-usage"

    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult:
        return EmbeddingResult(embeddings=[[1.0] for _ in texts], usage=None)


class RateLimitedProvider(ReportedUsageProvider):
    async def embed_with_usage(self, texts: list[str]) -> EmbeddingResult:
        self.calls += 1
        if self.calls == 1:
            response = httpx2.Response(
                429,
                headers={"retry-after": "0"},
                request=httpx2.Request("POST", "https://provider.test/embeddings"),
            )
            raise RateLimitError("rate limited", response=response, body=None)
        return EmbeddingResult(
            embeddings=[[1.0] for _ in texts],
            usage=EmbeddingUsage(
                provider=self.provider,
                model=self.model,
                input_count=len(texts),
                input_tokens=4,
                billed_cost_usd=None,
            ),
        )


async def test_records_provider_usage_without_sensitive_embedding_data() -> None:
    store = InMemoryEmbeddingUsageStore()
    client = EmbeddingUsageAuditor(
        ReportedUsageProvider(),
        store,
        query_max_input_tokens=100,
        query_max_calls=1,
        ingestion_max_input_tokens=100,
        ingestion_max_calls=10,
    )

    with structlog.testing.capture_logs() as captured:
        async with client.operation(EmbeddingOperation.QUERY):
            assert await client.embed(["private question"]) == [[1.0]]

    [event] = await store.events()
    assert event.operation == "query"
    assert event.provider == "openrouter"
    assert event.model == "example/embed-v1"
    assert event.input_count == 1
    assert event.input_tokens == 17
    assert event.billed_cost_usd == Decimal("0.00042")
    assert event.estimated_input_tokens is not None
    assert event.limit_applied is True
    assert event.outcome == "completed"
    [log] = captured
    assert log["event"] == "embedding_usage_recorded"
    assert log["correlation_id"] == event.correlation_id
    assert "private question" not in str(log)
    assert "embedding" not in log


async def test_records_unknown_usage_and_the_ingestion_operation() -> None:
    store = InMemoryEmbeddingUsageStore()
    client = EmbeddingUsageAuditor(
        MissingUsageProvider(),
        store,
        query_max_input_tokens=100,
        query_max_calls=1,
        ingestion_max_input_tokens=100,
        ingestion_max_calls=10,
    )

    async with client.operation(EmbeddingOperation.INGESTION):
        assert await client.embed(["document text"]) == [[1.0]]

    [event] = await store.events()
    assert event.operation == "ingestion"
    assert event.provider == "provider-without-usage"
    assert event.model == "model-without-usage"
    assert event.input_tokens is None
    assert event.billed_cost_usd is None


async def test_rejects_a_query_limit_and_records_an_auditable_event() -> None:
    provider = ReportedUsageProvider()
    store = InMemoryEmbeddingUsageStore()
    client = EmbeddingUsageAuditor(
        provider,
        store,
        query_max_input_tokens=3,
        query_max_calls=1,
        ingestion_max_input_tokens=100,
        ingestion_max_calls=10,
    )

    with pytest.raises(EmbeddingLimitExceededError):
        async with client.operation(EmbeddingOperation.QUERY):
            await client.embed(["four"])

    assert provider.calls == 0
    [event] = await store.events()
    assert event.operation == "query"
    assert event.outcome == "limit_exceeded"
    assert event.limit_applied is True


async def test_rejects_an_optional_rate_card_cost_ceiling_before_dispatch() -> None:
    provider = ReportedUsageProvider()
    store = InMemoryEmbeddingUsageStore()
    client = EmbeddingUsageAuditor(
        provider,
        store,
        query_max_input_tokens=100,
        query_max_calls=1,
        ingestion_max_input_tokens=100,
        ingestion_max_calls=10,
        rate_card=EmbeddingRateCard("test-v1", Decimal("1")),
        query_max_estimated_cost_usd=Decimal("0.000003"),
    )

    with pytest.raises(EmbeddingLimitExceededError):
        async with client.operation(EmbeddingOperation.QUERY):
            await client.embed(["four"])

    assert provider.calls == 0
    [event] = await store.events()
    assert event.rate_card_version == "test-v1"
    assert event.estimated_cost_usd == Decimal("0.000004")
    assert event.billed_cost_usd is None
    assert event.outcome == "limit_exceeded"


async def test_records_each_rate_limited_provider_attempt_before_retrying(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = RateLimitedProvider()
    store = InMemoryEmbeddingUsageStore()
    client = EmbeddingUsageAuditor(
        provider,
        store,
        query_max_input_tokens=100,
        query_max_calls=2,
        ingestion_max_input_tokens=100,
        ingestion_max_calls=10,
    )
    sleeps: list[float] = []

    async def record_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("knowledge_service.embeddings.audit.asyncio.sleep", record_sleep)
    async with client.operation(EmbeddingOperation.QUERY):
        assert await client.embed(["text"]) == [[1.0]]

    events = await store.events()
    assert provider.calls == 2
    assert [event.outcome for event in events] == ["provider_failed", "completed"]
    assert [event.input_count for event in events] == [1, 1]
    assert sleeps == [0.0]


async def test_audit_only_mode_allows_a_rate_limited_retry_beyond_the_call_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = RateLimitedProvider()
    store = InMemoryEmbeddingUsageStore()
    client = EmbeddingUsageAuditor(
        provider,
        store,
        query_max_input_tokens=3,
        query_max_calls=1,
        ingestion_max_input_tokens=3,
        ingestion_max_calls=1,
        limits_enabled=False,
    )

    async def skip_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("knowledge_service.embeddings.audit.asyncio.sleep", skip_sleep)
    async with client.operation(EmbeddingOperation.QUERY):
        assert await client.embed(["text"]) == [[1.0]]

    events = await store.events()
    assert provider.calls == 2
    assert [event.outcome for event in events] == ["provider_failed", "completed"]
    assert all(event.limit_applied is False for event in events)


async def test_ingestion_records_one_event_for_each_provider_batch(tmp_path: Path) -> None:
    provider = FakeEmbeddingClient()
    store = InMemoryEmbeddingUsageStore()
    client = EmbeddingUsageAuditor(
        provider,
        store,
        query_max_input_tokens=100,
        query_max_calls=1,
        ingestion_max_input_tokens=100_000,
        ingestion_max_calls=100,
    )

    await ingest_pdf(
        FIXTURE,
        product="PolicyCenter",
        document_type="Config",
        canonical_root=tmp_path / "canonical-documents",
        embedding_client=client,
        vector_store=InMemoryVectorStore(),
    )

    events = await store.events()
    assert events
    assert all(event.operation == "ingestion" for event in events)
    assert all(event.outcome == "completed" for event in events)
    assert sum(event.input_count for event in events) > 0
