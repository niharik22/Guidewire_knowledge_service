"""LLMClient adapter backed by the OpenAI chat completions API.

Not yet exercised against a live OpenAI account in this project (same status as
OpenAIEmbeddingClient) — verify the configured model name and rate limits against OpenAI's
current API docs before enabling LLM_PROVIDER=openai in production.
"""

from typing import Any, cast

from openai import AsyncOpenAI

from .client import GenerationUsage, LLMResponse, Message


class OpenAILLMClient:
    """LLMClient adapter backed by an OpenAI chat completion model."""

    def __init__(self, api_key: str, model: str) -> None:
        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model

    @property
    def provider(self) -> str:
        return "openai"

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
            ),
        )
