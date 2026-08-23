"""LLMClient adapter backed by Azure OpenAI's chat completions API.

Not yet exercised against a live Azure account in this project — verify the configured
deployment name, API version, and rate limits against the target Azure resource before
enabling LLM_PROVIDER=azure in production. Azure OpenAI addresses a model by its deployment
name, not the underlying model name, unlike the other adapters here.
"""

from typing import Any, cast

from openai import AsyncAzureOpenAI

from .client import LLMResponse, Message


class AzureOpenAILLMClient:
    """LLMClient adapter backed by an Azure OpenAI chat completion deployment."""

    def __init__(self, api_key: str, endpoint: str, deployment: str, api_version: str) -> None:
        self._client = AsyncAzureOpenAI(
            api_key=api_key, azure_endpoint=endpoint, api_version=api_version
        )
        self._deployment = deployment

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse:
        response = await self._client.chat.completions.create(
            model=self._deployment,
            max_tokens=max_tokens,
            messages=cast(
                Any,
                [{"role": message.role, "content": message.content} for message in messages],
            ),
        )
        return LLMResponse(content=response.choices[0].message.content or "")
