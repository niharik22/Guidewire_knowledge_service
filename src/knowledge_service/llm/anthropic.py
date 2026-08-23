"""LLMClient adapter backed by the Anthropic Messages API.

Not yet exercised against a live Anthropic account in this project — verify the configured
model name and rate limits against Anthropic's current API docs before enabling
LLM_PROVIDER=anthropic in production. Anthropic's Messages API takes the system prompt as a
separate top-level parameter rather than a "system"-role message, unlike the OpenAI-shaped
adapters here — this adapter is the one place that distinction is handled.
"""

from typing import Any, cast

from anthropic import AsyncAnthropic

from .client import LLMResponse, Message


class AnthropicLLMClient:
    """LLMClient adapter backed by an Anthropic Claude model."""

    def __init__(self, api_key: str, model: str) -> None:
        self._client = AsyncAnthropic(api_key=api_key)
        self._model = model

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
        system_text = "\n\n".join(message.content for message in messages if message.role == "system")
        conversation = [
            {"role": message.role, "content": message.content}
            for message in messages
            if message.role != "system"
        ]
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=max_tokens,
            system=system_text or "",
            messages=cast(Any, conversation),
        )
        return LLMResponse(
            content="".join(block.text for block in response.content if block.type == "text")
        )
