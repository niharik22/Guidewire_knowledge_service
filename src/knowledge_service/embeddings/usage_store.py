from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal, Protocol, cast

from pydantic import BaseModel
from sqlalchemy import Boolean, Column, DateTime, Integer, MetaData, Numeric, String, Table, func, select
from sqlalchemy.ext.asyncio import AsyncEngine


class EmbeddingUsageEvent(BaseModel):
    """One auditable provider attempt, never containing source text or vectors."""

    event_id: str
    recorded_at: datetime
    correlation_id: str
    operation: Literal["query", "ingestion"]
    provider: str | None
    model: str | None
    input_count: int
    estimated_input_tokens: int | None
    input_tokens: int | None
    estimated_cost_usd: Decimal | None
    billed_cost_usd: Decimal | None
    rate_card_version: str | None
    limit_applied: bool
    outcome: Literal["completed", "limit_exceeded", "provider_failed"]


class EmbeddingUsageAggregate(BaseModel):
    correlation_id: str
    operation: Literal["query", "ingestion"]
    provider: str | None
    model: str | None
    event_count: int
    input_count: int
    input_tokens: int | None
    billed_cost_usd: Decimal | None


class EmbeddingUsageStore(Protocol):
    async def ensure_schema(self) -> None: ...

    async def record(self, event: EmbeddingUsageEvent) -> None: ...

    async def aggregates(
        self, *, start: datetime | None = None, end: datetime | None = None
    ) -> list[EmbeddingUsageAggregate]: ...


class InMemoryEmbeddingUsageStore:
    """Audit-store adapter for isolated tests; it deliberately persists no text or vectors."""

    def __init__(self) -> None:
        self._events: list[EmbeddingUsageEvent] = []

    async def ensure_schema(self) -> None:
        return None

    async def record(self, event: EmbeddingUsageEvent) -> None:
        self._events.append(event)

    async def events(self) -> Sequence[EmbeddingUsageEvent]:
        return tuple(self._events)

    async def aggregates(
        self, *, start: datetime | None = None, end: datetime | None = None
    ) -> list[EmbeddingUsageAggregate]:
        grouped: dict[tuple[str, str, str | None, str | None], list[EmbeddingUsageEvent]] = {}
        for event in self._events:
            if (start is not None and event.recorded_at < start) or (
                end is not None and event.recorded_at >= end
            ):
                continue
            key = (event.correlation_id, event.operation, event.provider, event.model)
            grouped.setdefault(key, []).append(event)
        return [
            EmbeddingUsageAggregate(
                correlation_id=correlation_id,
                operation=cast(Literal["query", "ingestion"], operation),
                provider=provider,
                model=model,
                event_count=len(events),
                input_count=sum(event.input_count for event in events),
                input_tokens=_sum_known_ints(event.input_tokens for event in events),
                billed_cost_usd=_sum_known_decimals(event.billed_cost_usd for event in events),
            )
            for (correlation_id, operation, provider, model), events in sorted(grouped.items())
        ]


_metadata = MetaData()
_usage_events = Table(
    "embedding_usage_events",
    _metadata,
    Column("event_id", String, primary_key=True),
    Column("recorded_at", DateTime(timezone=True), nullable=False, index=True),
    Column("correlation_id", String, nullable=False, index=True),
    Column("operation", String, nullable=False, index=True),
    Column("provider", String, nullable=True, index=True),
    Column("model", String, nullable=True, index=True),
    Column("input_count", Integer, nullable=False),
    Column("estimated_input_tokens", Integer, nullable=True),
    Column("input_tokens", Integer, nullable=True),
    Column("estimated_cost_usd", Numeric(18, 9), nullable=True),
    Column("billed_cost_usd", Numeric(18, 9), nullable=True),
    Column("rate_card_version", String, nullable=True),
    Column("limit_applied", Boolean, nullable=False),
    Column("outcome", String, nullable=False),
)


class PgEmbeddingUsageStore:
    """Postgres adapter for aggregateable embedding usage audit events."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def ensure_schema(self) -> None:
        async with self._engine.begin() as conn:
            await conn.run_sync(_metadata.create_all)

    async def record(self, event: EmbeddingUsageEvent) -> None:
        async with self._engine.begin() as conn:
            await conn.execute(_usage_events.insert().values(event.model_dump()))

    async def aggregates(
        self, *, start: datetime | None = None, end: datetime | None = None
    ) -> list[EmbeddingUsageAggregate]:
        statement = (
            select(
                _usage_events.c.correlation_id,
                _usage_events.c.operation,
                _usage_events.c.provider,
                _usage_events.c.model,
                func.count().label("event_count"),
                func.sum(_usage_events.c.input_count).label("input_count"),
                func.sum(_usage_events.c.input_tokens).label("input_tokens"),
                func.sum(_usage_events.c.billed_cost_usd).label("billed_cost_usd"),
            )
            .group_by(
                _usage_events.c.correlation_id,
                _usage_events.c.operation,
                _usage_events.c.provider,
                _usage_events.c.model,
            )
            .order_by(
                _usage_events.c.correlation_id,
                _usage_events.c.operation,
                _usage_events.c.provider,
                _usage_events.c.model,
            )
        )
        if start is not None:
            statement = statement.where(_usage_events.c.recorded_at >= start)
        if end is not None:
            statement = statement.where(_usage_events.c.recorded_at < end)
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return [EmbeddingUsageAggregate.model_validate(row) for row in rows]


def new_event_timestamp() -> datetime:
    return datetime.now(UTC)


def _sum_known_ints(values: Iterable[int | None]) -> int | None:
    materialized: list[int | None] = list(values)
    if not materialized or any(value is None for value in materialized):
        return None
    return sum(value for value in materialized if value is not None)


def _sum_known_decimals(values: Iterable[Decimal | None]) -> Decimal | None:
    materialized: list[Decimal | None] = list(values)
    if not materialized or any(value is None for value in materialized):
        return None
    return sum((value for value in materialized if value is not None), start=Decimal("0"))
