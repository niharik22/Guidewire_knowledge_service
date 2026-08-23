import asyncio
from decimal import Decimal

import pytest
from structlog.testing import capture_logs

from knowledge_service.llm.audit import (
    GenerationLimitExceededError,
    GenerationRateCard,
    GenerationTimedOutError,
    GenerationUsageAuditor,
)
from knowledge_service.llm.client import GenerationUsage, LLMResponse, Message
from knowledge_service.llm.fake import FakeLLMClient


class UsageReportingLLM:
    provider = "openrouter"
    model = "configured-model"

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
        return LLMResponse(
            content="Set the flag. [c1]",
            usage=GenerationUsage(
                provider="openrouter",
                model="provider-reported-model",
                prompt_tokens=11,
                completion_tokens=7,
                billed_cost_usd=Decimal("0.004"),
            ),
        )


def _messages() -> list[Message]:
    return [Message(role="user", content="Question: How do I enable it?")]


async def test_records_provider_usage_and_uses_actual_tokens_for_rate_card_cost() -> None:
    auditor = GenerationUsageAuditor(
        UsageReportingLLM(),
        timeout_seconds=1,
        rate_card=GenerationRateCard(
            version="test-card",
            input_cost_per_million_tokens_usd=Decimal("2"),
            output_cost_per_million_tokens_usd=Decimal("4"),
        ),
    )

    with capture_logs() as logs:
        response = await auditor.generate(messages=_messages(), max_tokens=20)

    assert response.content == "Set the flag. [c1]"
    event = next(event for event in logs if event["event"] == "generation_usage_recorded")
    assert event["operation"] == "synthesis"
    assert event["provider"] == "openrouter"
    assert event["model"] == "provider-reported-model"
    assert event["model_source"] == "provider_reported"
    assert event["prompt_tokens"] == 11
    assert event["completion_tokens"] == 7
    assert event["estimated_cost_usd"] == Decimal("0.00005")
    assert event["billed_cost_usd"] == Decimal("0.004")
    assert event["maximum_possible_cost_usd"] is not None
    assert event["rate_card_version"] == "test-card"
    assert event["budget_enforcement_enabled"] is False
    assert event["outcome"] == "completed"
    assert "Question: How do I enable it?" not in str(event)
    assert "content" not in event


async def test_fake_client_is_audited_with_zero_billed_cost() -> None:
    auditor = GenerationUsageAuditor(FakeLLMClient(), timeout_seconds=1)

    with capture_logs() as logs:
        await auditor.generate(messages=_messages(), max_tokens=20)

    event = next(event for event in logs if event["event"] == "generation_usage_recorded")
    assert event["provider"] == "fake"
    assert event["model"] == "deterministic"
    assert event["billed_cost_usd"] == Decimal("0")
    assert event["outcome"] == "completed"


async def test_cost_ceiling_blocks_before_provider_dispatch_and_logs_limit_event() -> None:
    class MustNotRun(UsageReportingLLM):
        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            raise AssertionError("provider must not be called when the preflight ceiling rejects")

    auditor = GenerationUsageAuditor(
        MustNotRun(),
        timeout_seconds=1,
        limits_enabled=True,
        rate_card=GenerationRateCard(
            version="test-card",
            input_cost_per_million_tokens_usd=Decimal("1"),
            output_cost_per_million_tokens_usd=Decimal("1"),
        ),
        max_estimated_cost_usd=Decimal("0.000001"),
    )

    with capture_logs() as logs, pytest.raises(GenerationLimitExceededError):
        await auditor.generate(messages=_messages(), max_tokens=20)

    event = next(event for event in logs if event["event"] == "generation_usage_recorded")
    assert event["outcome"] == "limit_exceeded"
    assert event["maximum_possible_cost_usd"] > Decimal("0.000001")
    assert event["budget_enforcement_enabled"] is True


async def test_timeout_is_audited_without_a_provider_retry() -> None:
    class HangingLLM:
        provider = "test"
        model = "slow"

        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    auditor = GenerationUsageAuditor(HangingLLM(), timeout_seconds=0.01)

    with capture_logs() as logs, pytest.raises(GenerationTimedOutError):
        await auditor.generate(messages=_messages(), max_tokens=20)

    event = next(event for event in logs if event["event"] == "generation_usage_recorded")
    assert event["outcome"] == "timed_out"


async def test_provider_failure_is_audited_and_reraised() -> None:
    class FailingLLM:
        provider = "test"
        model = "broken"

        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            raise RuntimeError("provider unavailable")

    auditor = GenerationUsageAuditor(FailingLLM(), timeout_seconds=1)

    with capture_logs() as logs, pytest.raises(RuntimeError, match="provider unavailable"):
        await auditor.generate(messages=_messages(), max_tokens=20)

    event = next(event for event in logs if event["event"] == "generation_usage_recorded")
    assert event["outcome"] == "provider_failed"


async def test_cancellation_is_audited_and_propagated() -> None:
    class HangingLLM:
        provider = "test"
        model = "slow"

        async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    auditor = GenerationUsageAuditor(HangingLLM(), timeout_seconds=1)
    with capture_logs() as logs:
        task = asyncio.create_task(auditor.generate(messages=_messages(), max_tokens=20))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    event = next(event for event in logs if event["event"] == "generation_usage_recorded")
    assert event["outcome"] == "cancelled"


async def test_audit_logging_failure_does_not_fail_a_successful_generation(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    auditor = GenerationUsageAuditor(UsageReportingLLM(), timeout_seconds=1)
    monkeypatch.setattr("knowledge_service.llm.audit.logger.info", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError()))

    response = await auditor.generate(messages=_messages(), max_tokens=20)

    assert response.content == "Set the flag. [c1]"
