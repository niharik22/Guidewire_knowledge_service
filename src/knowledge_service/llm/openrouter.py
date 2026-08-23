"""LLMClient adapter for OpenRouter's OpenAI-compatible chat completions API.

This is the intended primary adapter once LLM_PROVIDER=openrouter is configured with a real
OPENROUTER_API_KEY (mirroring the embedding adapter's free-tier-first choice) — but as of this
ticket it has only been exercised through the deterministic fake/mocked-SDK test pattern, the
same as the other three adapters in this package. A real call against a live OpenRouter
account is still an operator-approved verification step, not something this ticket performed.
"""

from typing import Any, cast

from openai import AsyncOpenAI

from .client import LLMResponse, Message


class OpenRouterLLMClient:
    """LLMClient adapter backed by an OpenRouter chat completion model."""

    def __init__(self, api_key: str, model: str) -> None:
        self._client = AsyncOpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")
        self._model = model

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
        response = await self._client.chat.completions.create(
            model=self._model,
            max_tokens=max_tokens,
            messages=cast(
                Any,
                [{"role": message.role, "content": message.content} for message in messages],
            ),
        )
        return LLMResponse(content=response.choices[0].message.content or "")
