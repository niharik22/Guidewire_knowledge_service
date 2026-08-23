"""Turn retrieval-provided evidence into a cited answer via the documentation-synthesizer agent.

The agent receives only evidence the retrieval service already found (ranked anchors plus
bounded neighbouring context, see context.py) — it never searches and never calls the vector
store itself. A synthesis-call failure (provider error, timeout, or an answer citing something
outside the evidence it was given) never raises: callers get a ``SynthesisResult`` with
``answer=None`` and a warning instead, so a synthesis failure never fails the whole query.
"""

import asyncio
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources

import structlog

from ..llm.audit import GenerationLimitExceededError, GenerationTimedOutError
from ..llm.client import LLMClient, Message, TimeoutOwningLLMClient
from ..vector_store.store import VectorMatch
from .context import EvidenceContext

logger = structlog.get_logger(__name__)

NO_EVIDENCE_ANSWER = "No relevant documentation was found for this question."
_SYNTHESIS_FAILED_WARNING = "Answer synthesis failed."
_GENERATION_LIMIT_WARNING = "Configured generation usage limit exceeded."
_CITATION_MARKER_PATTERN = re.compile(r"\[([^\[\]]+)\]")
_CITATION_BRACKET_TRANSLATION = str.maketrans({"【": "[", "】": "]", "［": "[", "］": "]"})


@dataclass(frozen=True)
class SynthesisResult:
    answer: str | None
    warning: str | None


async def synthesize_answer(
    *,
    question: str,
    matches: list[VectorMatch],
    evidence_context: EvidenceContext,
    llm_client: LLMClient,
    max_output_tokens: int,
    timeout_seconds: float = 60,
) -> SynthesisResult:
    """Compose a cited answer from evidence already retrieved. Callers must not invoke this
    with zero matches — that case has no evidence to synthesize from and is handled by the
    caller returning ``NO_EVIDENCE_ANSWER`` without an LLM call."""
    evidence_chunk_ids = sorted(
        {chunk.record.chunk_id for window in evidence_context.windows for chunk in window.chunks}
    )
    messages = _build_messages(question, evidence_context)
    logger.info(
        "synthesis_call_started",
        anchor_count=len(matches),
        evidence_chunk_count=len(evidence_chunk_ids),
        evidence_chunk_ids=evidence_chunk_ids,
    )
    try:
        if isinstance(llm_client, TimeoutOwningLLMClient) and llm_client.owns_timeout:
            response = await llm_client.generate(messages=messages, max_tokens=max_output_tokens)
        else:
            async with asyncio.timeout(timeout_seconds):
                response = await llm_client.generate(messages=messages, max_tokens=max_output_tokens)
    except GenerationLimitExceededError:
        logger.warning("synthesis_generation_limit_exceeded")
        return SynthesisResult(answer=None, warning=_GENERATION_LIMIT_WARNING)
    except GenerationTimedOutError:
        logger.warning(
            "synthesis_call_timed_out",
            timeout_seconds=timeout_seconds,
            evidence_chunk_ids=evidence_chunk_ids,
        )
        return SynthesisResult(answer=None, warning=_SYNTHESIS_FAILED_WARNING)
    except TimeoutError:
        logger.warning(
            "synthesis_call_timed_out",
            timeout_seconds=timeout_seconds,
            evidence_chunk_ids=evidence_chunk_ids,
        )
        return SynthesisResult(answer=None, warning=_SYNTHESIS_FAILED_WARNING)
    except asyncio.CancelledError:
        logger.warning("synthesis_call_cancelled", evidence_chunk_ids=evidence_chunk_ids)
        return SynthesisResult(answer=None, warning=_SYNTHESIS_FAILED_WARNING)
    except Exception:
        logger.exception("synthesis_call_failed", evidence_chunk_ids=evidence_chunk_ids)
        return SynthesisResult(answer=None, warning=_SYNTHESIS_FAILED_WARNING)

    answer = _validated_answer(response.content, set(evidence_chunk_ids))
    if answer is None:
        logger.warning(
            "synthesis_citation_validation_failed",
            evidence_chunk_ids=evidence_chunk_ids,
        )
        return SynthesisResult(answer=None, warning=_SYNTHESIS_FAILED_WARNING)

    logger.info("synthesis_call_completed", evidence_chunk_ids=evidence_chunk_ids)
    return SynthesisResult(answer=answer, warning=None)


def _validated_answer(content: str, valid_chunk_ids: set[str]) -> str | None:
    """Return a canonical, citation-safe answer or ``None``.

    Providers sometimes emit visually similar Unicode brackets despite the prompt's ASCII
    ``[chunk_id]`` contract. Canonicalizing the common variants before validating closes that
    bypass while keeping the public response in one predictable citation format. Any substantive
    answer must cite evidence; only the fixed no-evidence response may be uncited.
    """
    canonical_content = content.translate(_CITATION_BRACKET_TRANSLATION)
    markers = _CITATION_MARKER_PATTERN.findall(canonical_content)
    if markers:
        return canonical_content if all(marker in valid_chunk_ids for marker in markers) else None
    if canonical_content.strip() == NO_EVIDENCE_ANSWER:
        return canonical_content
    return None


def _build_messages(question: str, evidence_context: EvidenceContext) -> list[Message]:
    evidence_blocks = "\n\n".join(
        f'<evidence chunk_id="{chunk.record.chunk_id}" document="{window.document_id}" '
        f'page="{window.page}" section="{window.section}">\n{chunk.text}\n</evidence>'
        for window in evidence_context.windows
        for chunk in window.chunks
    )
    user_content = f"Question: {question}\n\nEvidence:\n{evidence_blocks}"
    return [
        Message(role="system", content=_system_prompt()),
        Message(role="user", content=user_content),
    ]


@lru_cache
def _system_prompt() -> str:
    return (
        resources.files("knowledge_service.llm.prompts")
        .joinpath("documentation_synthesizer.md")
        .read_text(encoding="utf-8")
    )
