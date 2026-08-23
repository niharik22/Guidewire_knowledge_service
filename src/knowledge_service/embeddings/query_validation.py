from dataclasses import dataclass

from .client import EmbeddingClient


@dataclass(frozen=True)
class QuestionTooLargeError(ValueError):
    """Raised before retrieval when a question cannot fit the selected embedding model."""

    question_bytes: int
    max_input_bytes: int


def validate_question_input_size(
    question: str,
    embedding_client: EmbeddingClient,
    *,
    configured_max_input_bytes: int | None,
) -> None:
    """Apply the server-owned, adapter-aware ceiling without altering the caller's question."""
    max_input_bytes = _effective_max_input_bytes(
        embedding_client.max_input_bytes, configured_max_input_bytes
    )
    if max_input_bytes is None:
        return

    question_bytes = len(question.encode("utf-8"))
    if question_bytes > max_input_bytes:
        raise QuestionTooLargeError(
            question_bytes=question_bytes,
            max_input_bytes=max_input_bytes,
        )


def _effective_max_input_bytes(
    adapter_max_input_bytes: int | None, configured_max_input_bytes: int | None
) -> int | None:
    if adapter_max_input_bytes is None:
        return configured_max_input_bytes
    if configured_max_input_bytes is None:
        return adapter_max_input_bytes
    return min(adapter_max_input_bytes, configured_max_input_bytes)
