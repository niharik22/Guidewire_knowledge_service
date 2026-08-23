"""LLMClient adapter for OpenRouter's OpenAI-compatible chat completions API.

This is the intended primary adapter once LLM_PROVIDER=openrouter is configured with a real
OPENROUTER_API_KEY (mirroring the embedding adapter's free-tier-first choice) — but as of this
ticket it has only been exercised through the deterministic fake/mocked-SDK test pattern, the
same as the other three adapters in this package. A real call against a live OpenRouter
account is still an operator-approved verification step, not something this ticket performed.
"""

from decimal import Decimal, InvalidOperation
from typing import Any, cast

from openai import AsyncOpenAI

from .client import GenerationUsage, LLMResponse, Message


class OpenRouterLLMClient:
    """LLMClient adapter backed by an OpenRouter chat completion model."""

    def __init__(self, api_key: str, model: str) -> None:
        self._client = AsyncOpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")
        self._model = model

    @property
    def provider(self) -> str:
        return "openrouter"

    @property
    def model(self) -> str:
        return self._model

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
        response = await self._client.chat.completions.create(
            model=self._model,
            max_tokens=max_tokens,
            messages=cast(
                Any,
                [{"role": message.role, "content": message.content} for message in messages],
            ),
        )
        usage = getattr(response, "usage", None)
        return LLMResponse(
            content=response.choices[0].message.content or "",
            usage=GenerationUsage(
                provider=self.provider,
                model=getattr(response, "model", None),
                prompt_tokens=getattr(usage, "prompt_tokens", None),
                completion_tokens=getattr(usage, "completion_tokens", None),
                billed_cost_usd=_reported_billed_cost(usage),
            ),
        )


def _reported_billed_cost(usage: Any) -> Decimal | None:
    """OpenRouter may expose a billed request cost outside OpenAI's standard usage shape."""
    for attribute in ("cost", "total_cost", "billed_cost"):
        value: Any = getattr(usage, attribute, None)
        if value is None:
            continue
        try:
            return Decimal(str(value))
        except InvalidOperation:
            continue
    return None
