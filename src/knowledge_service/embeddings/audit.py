import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import AsyncContextManager, Literal, Protocol, runtime_checkable
from uuid import uuid4

import structlog
from openai import RateLimitError

from ..logging import get_correlation_id
from ..config.settings import Settings
from .client import EmbeddingClient, EmbeddingResult, UsageReportingEmbeddingClient
from .usage_store import EmbeddingUsageEvent, EmbeddingUsageStore, new_event_timestamp

logger = structlog.get_logger(__name__)

_MAX_RATE_LIMIT_RETRIES = 6
_INITIAL_RETRY_DELAY_SECONDS = 2.0


class EmbeddingOperation(StrEnum):
    QUERY = "query"
    INGESTION = "ingestion"


class EmbeddingLimitExceededError(RuntimeError):
    """Raised before a provider call when a server-owned embedding limit would be exceeded."""


@dataclass(frozen=True)
class EmbeddingBudget:
    max_input_tokens: int
    max_calls: int
    max_estimated_cost_usd: Decimal | None = None


@dataclass(frozen=True)
class EmbeddingRateCard:
    version: str
    input_cost_per_million_tokens_usd: Decimal


@dataclass
class _OperationState:
    operation: EmbeddingOperation
    correlation_id: str
    calls: int = 0
    estimated_input_tokens: int = 0
    estimated_cost_usd: Decimal = Decimal("0")


_operation_state: ContextVar[_OperationState | None] = ContextVar(
    "embedding_operation_state", default=None
)


@runtime_checkable
class OperationScopedEmbeddingClient(EmbeddingClient, Protocol):
    def operation(self, operation: EmbeddingOperation) -> AsyncContextManager[None]: ...


class EmbeddingUsageAuditor:
    """Deep operation-scoped adapter for limits, batched provider calls, logs, and audit storage."""

    def __init__(
        self,
        provider: UsageReportingEmbeddingClient,
        usage_store: EmbeddingUsageStore,
        *,
        query_max_input_tokens: int,
        query_max_calls: int,
        ingestion_max_input_tokens: int,
        ingestion_max_calls: int,
        limits_enabled: bool = True,
        rate_card: EmbeddingRateCard | None = None,
        query_max_estimated_cost_usd: Decimal | None = None,
        ingestion_max_estimated_cost_usd: Decimal | None = None,
    ) -> None:
        self._provider = provider
        self._usage_store = usage_store
        self._budgets = {
            EmbeddingOperation.QUERY: EmbeddingBudget(
                query_max_input_tokens, query_max_calls, query_max_estimated_cost_usd
            ),
            EmbeddingOperation.INGESTION: EmbeddingBudget(
                ingestion_max_input_tokens, ingestion_max_calls, ingestion_max_estimated_cost_usd
            ),
        }
        self._limits_enabled = limits_enabled
        self._rate_card = rate_card
        self.max_input_bytes = provider.max_input_bytes

    @asynccontextmanager
    async def operation(self, operation: EmbeddingOperation) -> AsyncIterator[None]:
        if _operation_state.get() is not None:
            raise RuntimeError("An embedding operation is already active in this task.")
        state = _OperationState(
            operation=operation,
            correlation_id=get_correlation_id() or str(uuid4()),
        )
        token = _operation_state.set(state)
        try:
            yield
        finally:
            _operation_state.reset(token)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        state = _operation_state.get()
        if state is None:
            raise RuntimeError("EmbeddingUsageAuditor.embed() requires an active operation context.")

        embeddings: list[list[float]] = []
        for batch in _batches(texts, self._provider.max_inputs_per_request):
            result = await self._embed_batch_with_audit(state, batch)
            embeddings.extend(result.embeddings)
        return embeddings

    async def _embed_batch_with_audit(
        self, state: _OperationState, batch: list[str]
    ) -> EmbeddingResult:
        for attempt in range(_MAX_RATE_LIMIT_RETRIES + 1):
            estimate = _estimate_input_tokens(batch)
            estimated_cost = _estimate_cost(estimate, self._rate_card)
            if self._would_exceed(state, estimate, estimated_cost):
                await self._record(
                    state,
                    input_count=len(batch),
                    estimated_input_tokens=estimate,
                    estimated_cost_usd=estimated_cost,
                    input_tokens=None,
                    billed_cost_usd=None,
                    outcome="limit_exceeded",
                )
                raise EmbeddingLimitExceededError(
                    f"Configured {state.operation} embedding budget would be exceeded before dispatch."
                )

            # A dispatched request consumes run budget even if the provider then fails.
            state.calls += 1
            state.estimated_input_tokens += estimate
            state.estimated_cost_usd += estimated_cost or Decimal("0")
            try:
                result = await self._provider.embed_with_usage(batch)
            except RateLimitError as error:
                await self._record(
                    state,
                    input_count=len(batch),
                    estimated_input_tokens=estimate,
                    estimated_cost_usd=estimated_cost,
                    input_tokens=None,
                    billed_cost_usd=None,
                    outcome="provider_failed",
                )
                # Preserve the provider's 429 when a retry would exceed a service budget;
                # it is the root cause, not a caller-supplied budget violation.
                if attempt == _MAX_RATE_LIMIT_RETRIES or self._would_exceed(
                    state, estimate, estimated_cost
                ):
                    raise
                await asyncio.sleep(_rate_limit_delay_seconds(error, attempt))
                continue
            except Exception:
                await self._record(
                    state,
                    input_count=len(batch),
                    estimated_input_tokens=estimate,
                    estimated_cost_usd=estimated_cost,
                    input_tokens=None,
                    billed_cost_usd=None,
                    outcome="provider_failed",
                )
                raise

            await self._record(
                state,
                input_count=len(batch),
                estimated_input_tokens=estimate,
                estimated_cost_usd=estimated_cost,
                input_tokens=result.usage.input_tokens if result.usage else None,
                billed_cost_usd=result.usage.billed_cost_usd if result.usage else None,
                outcome="completed",
                provider=result.usage.provider if result.usage else None,
                model=result.usage.model if result.usage else None,
            )
            return result
        raise AssertionError("unreachable")

    def _would_exceed(
        self, state: _OperationState, estimate: int, estimated_cost: Decimal | None
    ) -> bool:
        if not self._limits_enabled:
            return False
        budget = self._budgets[state.operation]
        if state.calls + 1 > budget.max_calls:
            return True
        if state.estimated_input_tokens + estimate > budget.max_input_tokens:
            return True
        return bool(
            budget.max_estimated_cost_usd is not None
            and estimated_cost is not None
            and state.estimated_cost_usd + estimated_cost > budget.max_estimated_cost_usd
        )

    async def _record(
        self,
        state: _OperationState,
        *,
        input_count: int,
        estimated_input_tokens: int,
        estimated_cost_usd: Decimal | None,
        input_tokens: int | None,
        billed_cost_usd: Decimal | None,
        outcome: Literal["completed", "limit_exceeded", "provider_failed"],
        provider: str | None = None,
        model: str | None = None,
    ) -> None:
        event = EmbeddingUsageEvent(
            event_id=str(uuid4()),
            recorded_at=new_event_timestamp(),
            correlation_id=state.correlation_id,
            operation=state.operation.value,
            provider=provider if provider is not None else getattr(self._provider, "provider", None),
            model=model if model is not None else getattr(self._provider, "model", None),
            input_count=input_count,
            estimated_input_tokens=estimated_input_tokens,
            input_tokens=input_tokens,
            estimated_cost_usd=estimated_cost_usd,
            billed_cost_usd=billed_cost_usd,
            rate_card_version=self._rate_card.version if self._rate_card else None,
            limit_applied=self._limits_enabled,
            outcome=outcome,
        )
        await self._usage_store.record(event)
        logger.info(
            "embedding_usage_recorded",
            event_id=event.event_id,
            correlation_id=event.correlation_id,
            operation=event.operation,
            provider=event.provider,
            model=event.model,
            input_count=event.input_count,
            estimated_input_tokens=event.estimated_input_tokens,
            input_tokens=event.input_tokens,
            estimated_cost_usd=event.estimated_cost_usd,
            billed_cost_usd=event.billed_cost_usd,
            rate_card_version=event.rate_card_version,
            limit_applied=event.limit_applied,
            outcome=event.outcome,
        )


@asynccontextmanager
async def embedding_operation(
    client: EmbeddingClient, operation: EmbeddingOperation
) -> AsyncIterator[None]:
    """Apply auditing when configured, while preserving lightweight fake adapters in isolated tests."""
    if isinstance(client, OperationScopedEmbeddingClient):
        async with client.operation(operation):
            yield
        return
    yield


def _batches(texts: list[str], max_inputs: int) -> list[list[str]]:
    return [texts[start : start + max_inputs] for start in range(0, len(texts), max_inputs)]


def _estimate_input_tokens(texts: list[str]) -> int:
    # UTF-8 bytes are a deliberately conservative, tokenizer-independent pre-dispatch estimate.
    return sum(len(text.encode("utf-8")) for text in texts)


def _estimate_cost(tokens: int, rate_card: EmbeddingRateCard | None) -> Decimal | None:
    if rate_card is None:
        return None
    return Decimal(tokens) * rate_card.input_cost_per_million_tokens_usd / Decimal("1000000")


def _rate_limit_delay_seconds(error: RateLimitError, attempt: int) -> float:
    retry_after = error.response.headers.get("retry-after")
    if retry_after is not None:
        try:
            return max(0.0, float(str(retry_after)))
        except ValueError:
            pass
    return _INITIAL_RETRY_DELAY_SECONDS * (2.0**attempt)


def build_embedding_usage_auditor(
    settings: Settings,
    provider: UsageReportingEmbeddingClient,
    usage_store: EmbeddingUsageStore,
) -> EmbeddingUsageAuditor:
    rate_card = (
        EmbeddingRateCard(
            version=settings.embedding_rate_card_version,
            input_cost_per_million_tokens_usd=settings.embedding_input_cost_per_million_tokens_usd,
        )
        if (
            settings.embedding_rate_card_version is not None
            and settings.embedding_input_cost_per_million_tokens_usd is not None
        )
        else None
    )
    return EmbeddingUsageAuditor(
        provider,
        usage_store,
        query_max_input_tokens=settings.embedding_query_max_input_tokens,
        query_max_calls=settings.embedding_query_max_calls,
        ingestion_max_input_tokens=settings.embedding_ingestion_max_input_tokens,
        ingestion_max_calls=settings.embedding_ingestion_max_calls,
        limits_enabled=settings.embedding_limits_enabled,
        rate_card=rate_card,
        query_max_estimated_cost_usd=settings.embedding_query_max_estimated_cost_usd,
        ingestion_max_estimated_cost_usd=settings.embedding_ingestion_max_estimated_cost_usd,
    )
