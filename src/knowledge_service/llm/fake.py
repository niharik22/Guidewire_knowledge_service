from .client import LLMResponse, Message


class FakeLLMClient:
    """Deterministic LLMClient for tests: returns a canned response derived from the last user
    message, with no network call and no real synthesis."""

    async def generate(self, *, messages: list[Message]) -> LLMResponse:
        last_user_message = next((m.content for m in reversed(messages) if m.role == "user"), "")
        return LLMResponse(content=f"[fake answer for: {last_user_message}]")
