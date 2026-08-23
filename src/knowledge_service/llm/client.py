from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class GenerationUsage:
    """Provider-neutral metadata from one LLM generation request.

    The payload deliberately contains no prompt, answer, or evidence data.  Providers that
    do not expose usage return ``None`` rather than making up token counts.
    """

    provider: str | None = None
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    billed_cost_usd: Decimal | None = None


class LLMResponse(BaseModel):
    content: str
    usage: GenerationUsage | None = None


class LLMClient(Protocol):
    """Swappable LLM provider used by the (optional) documentation-synthesizer agent.
    Concrete adapters implement this; synthesis code depends only on this Protocol."""

    async def generate(self, *, messages: list[Message], max_tokens: int) -> LLMResponse: ...


@runtime_checkable
class TimeoutOwningLLMClient(LLMClient, Protocol):
    """An LLM wrapper that applies the service-owned synthesis timeout itself."""

    @property
    def owns_timeout(self) -> bool: ...
