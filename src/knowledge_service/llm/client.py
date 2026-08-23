from typing import Literal, Protocol

from pydantic import BaseModel


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class LLMResponse(BaseModel):
    content: str


class LLMClient(Protocol):
    """Swappable LLM provider used by the (optional) documentation-synthesizer agent.
    Concrete adapters implement this; synthesis code depends only on this Protocol."""

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse: ...
