"""Structured-log-only auditing and optional cost control for synthesis calls.

Unlike embedding auditing, this module deliberately has no database store.  A generation
attempt is a single, request-scoped call and external log collection owns retention.
"""

import asyncio
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal
from uuid import uuid4

import structlog

from ..logging import get_correlation_id
from .client import LLMClient, LLMResponse, Message

logger = structlog.get_logger(__name__)


class GenerationLimitExceededError(RuntimeError):
    """Raised before dispatch when the configured per-call cost ceiling would be exceeded."""


class GenerationTimedOutError(TimeoutError):
    """A provider call exceeded the service-owned synthesis deadline and was audited."""


@dataclass(frozen=True)
class GenerationRateCard:
    version: str
    input_cost_per_million_tokens_usd: Decimal
    output_cost_per_million_tokens_usd: Decimal


class GenerationUsageAuditor:
    """One deep adapter that audits every generation and owns its deadline/cost preflight."""

    owns_timeout = True

    def __init__(
        self,
        provider: LLMClient,
        *,
        timeout_seconds: float,
        limits_enabled: bool = False,
        rate_card: GenerationRateCard | None = None,
        max_estimated_cost_usd: Decimal | None = None,
    ) -> None:
        self._provider = provider
        self._timeout_seconds = timeout_seconds
        self._limits_enabled = limits_enabled
        self._rate_card = rate_card
        self._max_estimated_cost_usd = max_estimated_cost_usd

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
        correlation_id = get_correlation_id() or str(uuid4())
        estimated_prompt_tokens = _estimate_prompt_tokens(messages)
        maximum_possible_cost_usd = _maximum_possible_cost(
            estimated_prompt_tokens, max_tokens, self._rate_card
        )
        if self._would_exceed(maximum_possible_cost_usd):
            self._record_safely(
                correlation_id=correlation_id,
                duration_ms=0,
                estimated_prompt_tokens=estimated_prompt_tokens,
                maximum_possible_cost_usd=maximum_possible_cost_usd,
                prompt_tokens=None,
                completion_tokens=None,
                estimated_cost_usd=None,
                billed_cost_usd=None,
                outcome="limit_exceeded",
            )
            raise GenerationLimitExceededError(
                "Configured generation cost ceiling would be exceeded before dispatch."
            )

        started_at = time.perf_counter()
        try:
            async with asyncio.timeout(self._timeout_seconds):
                response = await self._provider.generate(messages=messages, max_tokens=max_tokens)
        except TimeoutError as error:
            self._record_safely(
                correlation_id=correlation_id,
                duration_ms=_duration_ms(started_at),
                estimated_prompt_tokens=estimated_prompt_tokens,
                maximum_possible_cost_usd=maximum_possible_cost_usd,
                prompt_tokens=None,
                completion_tokens=None,
                estimated_cost_usd=None,
                billed_cost_usd=None,
                outcome="timed_out",
            )
            raise GenerationTimedOutError() from error
        except asyncio.CancelledError:
            self._record_safely(
                correlation_id=correlation_id,
                duration_ms=_duration_ms(started_at),
                estimated_prompt_tokens=estimated_prompt_tokens,
                maximum_possible_cost_usd=maximum_possible_cost_usd,
                prompt_tokens=None,
                completion_tokens=None,
                estimated_cost_usd=None,
                billed_cost_usd=None,
                outcome="cancelled",
            )
            raise
        except Exception:
            self._record_safely(
                correlation_id=correlation_id,
                duration_ms=_duration_ms(started_at),
                estimated_prompt_tokens=estimated_prompt_tokens,
                maximum_possible_cost_usd=maximum_possible_cost_usd,
                prompt_tokens=None,
                completion_tokens=None,
                estimated_cost_usd=None,
                billed_cost_usd=None,
                outcome="provider_failed",
            )
            raise

        usage = response.usage
        prompt_tokens = usage.prompt_tokens if usage else None
        completion_tokens = usage.completion_tokens if usage else None
        self._record_safely(
            correlation_id=correlation_id,
            duration_ms=_duration_ms(started_at),
            estimated_prompt_tokens=estimated_prompt_tokens,
            maximum_possible_cost_usd=maximum_possible_cost_usd,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_usd=_actual_cost(prompt_tokens, completion_tokens, self._rate_card),
            billed_cost_usd=usage.billed_cost_usd if usage else None,
            outcome="completed",
            provider=usage.provider if usage else None,
            reported_model=usage.model if usage else None,
        )
        return response

    def _would_exceed(self, maximum_possible_cost_usd: Decimal | None) -> bool:
        return bool(
            self._limits_enabled
            and self._max_estimated_cost_usd is not None
            and maximum_possible_cost_usd is not None
            and maximum_possible_cost_usd > self._max_estimated_cost_usd
        )

    def _record_safely(
        self,
        *,
        correlation_id: str,
        duration_ms: int,
        estimated_prompt_tokens: int,
        maximum_possible_cost_usd: Decimal | None,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        estimated_cost_usd: Decimal | None,
        billed_cost_usd: Decimal | None,
        outcome: Literal[
            "completed", "provider_failed", "timed_out", "cancelled", "limit_exceeded"
        ],
        provider: str | None = None,
        reported_model: str | None = None,
    ) -> None:
        """Logging must never make an otherwise valid query fail."""
        try:
            configured_model = getattr(self._provider, "model", None)
            logger.info(
                "generation_usage_recorded",
                event_id=str(uuid4()),
                correlation_id=correlation_id,
                operation="synthesis",
                provider=provider or getattr(self._provider, "provider", None),
                model=reported_model or configured_model,
                model_source="provider_reported" if reported_model else "configured",
                duration_ms=duration_ms,
                estimated_prompt_tokens=estimated_prompt_tokens,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                estimated_cost_usd=estimated_cost_usd,
                maximum_possible_cost_usd=maximum_possible_cost_usd,
                billed_cost_usd=billed_cost_usd,
                rate_card_version=self._rate_card.version if self._rate_card else None,
                budget_enforcement_enabled=self._limits_enabled,
                outcome=outcome,
            )
        except Exception:
            # An unavailable logger must not turn a successful generation into a failed query.
            pass


def build_generation_usage_auditor(
    provider: LLMClient,
    *,
    timeout_seconds: float,
    limits_enabled: bool,
    rate_card: GenerationRateCard | None,
    max_estimated_cost_usd: Decimal | None,
) -> GenerationUsageAuditor:
    return GenerationUsageAuditor(
        provider,
        timeout_seconds=timeout_seconds,
        limits_enabled=limits_enabled,
        rate_card=rate_card,
        max_estimated_cost_usd=max_estimated_cost_usd,
    )


def _estimate_prompt_tokens(messages: list[Message]) -> int:
    """Conservative, tokenizer-independent byte estimate for pre-dispatch budget checks."""
    return sum(len(message.content.encode("utf-8")) for message in messages)


def _maximum_possible_cost(
    prompt_tokens: int, max_output_tokens: int, rate_card: GenerationRateCard | None
) -> Decimal | None:
    if rate_card is None:
        return None
    return (
        Decimal(prompt_tokens) * rate_card.input_cost_per_million_tokens_usd
        + Decimal(max_output_tokens) * rate_card.output_cost_per_million_tokens_usd
    ) / Decimal("1000000")


def _actual_cost(
    prompt_tokens: int | None,
    completion_tokens: int | None,
    rate_card: GenerationRateCard | None,
) -> Decimal | None:
    if prompt_tokens is None or completion_tokens is None or rate_card is None:
        return None
    return (
        Decimal(prompt_tokens) * rate_card.input_cost_per_million_tokens_usd
        + Decimal(completion_tokens) * rate_card.output_cost_per_million_tokens_usd
    ) / Decimal("1000000")


def _duration_ms(started_at: float) -> int:
    return round((time.perf_counter() - started_at) * 1000)
