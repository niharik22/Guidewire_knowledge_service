import os
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from knowledge_service.db import create_engine
from knowledge_service.embeddings.usage_store import EmbeddingUsageEvent, PgEmbeddingUsageStore

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_PGVECTOR_INTEGRATION") != "1",
    reason="requires the local Docker Postgres service",
)


async def test_postgres_usage_events_persist_and_aggregate_by_audit_dimensions() -> None:
    engine = create_engine("postgresql+asyncpg://knowledge:knowledge@localhost:5432/knowledge")
    store = PgEmbeddingUsageStore(engine)
    correlation_id = f"ticket14-{uuid4()}"
    event_ids = [str(uuid4()), str(uuid4())]
    try:
        await store.ensure_schema()
        for event_id, input_tokens, cost in zip(
            event_ids, [10, 20], [Decimal("0.001"), Decimal("0.002")], strict=True
        ):
            await store.record(
                EmbeddingUsageEvent(
                    event_id=event_id,
                    recorded_at=datetime.now(UTC),
                    correlation_id=correlation_id,
                    operation="ingestion",
                    provider="openrouter",
                    model="example/embed-v1",
                    input_count=1,
                    estimated_input_tokens=input_tokens,
                    input_tokens=input_tokens,
                    estimated_cost_usd=cost,
                    billed_cost_usd=cost,
                    rate_card_version="test-v1",
                    limit_applied=True,
                    outcome="completed",
                )
            )

        aggregates = await store.aggregates()
        [aggregate] = [item for item in aggregates if item.correlation_id == correlation_id]

        assert aggregate.operation == "ingestion"
        assert aggregate.provider == "openrouter"
        assert aggregate.model == "example/embed-v1"
        assert aggregate.event_count == 2
        assert aggregate.input_count == 2
        assert aggregate.input_tokens == 30
        assert aggregate.billed_cost_usd == Decimal("0.003")
    finally:
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM embedding_usage_events WHERE event_id = ANY(:event_ids)"),
                {"event_ids": event_ids},
            )
        await engine.dispose()
