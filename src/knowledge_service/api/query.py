import structlog
from fastapi import APIRouter, Depends, HTTPException
from openai import RateLimitError
from pydantic import BaseModel

from ..config.settings import Settings
from ..dependencies import (
    get_app_settings,
    get_embedding_client,
    get_lexical_search_store,
    get_llm_client,
    get_vector_store,
)
from ..embeddings.client import EmbeddingClient
from ..embeddings.audit import EmbeddingLimitExceededError
from ..embeddings.query_validation import QuestionTooLargeError, validate_question_input_size
from ..llm.client import LLMClient
from ..logging import get_correlation_id
from ..retrieval.confidence import assess_retrieval
from ..retrieval.context import EvidenceContextBuilder
from ..retrieval.factory import build_retriever
from ..retrieval.mode import DEFAULT_SEARCH_MODE, SearchMode
from ..retrieval.synthesis import NO_EVIDENCE_ANSWER, synthesize_answer
from ..vector_store.store import LexicalSearchStore, VectorStore

router = APIRouter()
logger = structlog.get_logger(__name__)


class Filters(BaseModel):
    product: str | None = None
    document_type: str | None = None
    version: str | None = None


class QueryRequest(BaseModel):
    question: str
    filters: Filters | None = None
    search_mode: SearchMode = DEFAULT_SEARCH_MODE
    max_results: int = 8
    include_answer: bool = True
    include_results: bool = True


class ResultItem(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    product: str
    document_type: str
    version: str
    section: str
    page: int
    score: float
    extraction_method: str
    text: str


class QueryResponse(BaseModel):
    question: str
    filters: Filters
    search_mode: SearchMode
    results: list[ResultItem]
    answer: str | None
    confidence: str
    warnings: list[str]


@router.post("/v1/knowledge/query")
async def query_knowledge(
    request: QueryRequest,
    embedding_client: EmbeddingClient = Depends(get_embedding_client),
    vector_store: VectorStore = Depends(get_vector_store),
    lexical_search_store: LexicalSearchStore = Depends(get_lexical_search_store),
    llm_client: LLMClient = Depends(get_llm_client),
    settings: Settings = Depends(get_app_settings),
) -> QueryResponse:
    response_filters = request.filters or Filters()
    filters = response_filters.model_dump(exclude_none=True)
    try:
        validate_question_input_size(
            request.question,
            embedding_client,
            configured_max_input_bytes=settings.query_max_input_bytes,
        )
    except QuestionTooLargeError as error:
        logger.info(
            "knowledge_query_rejected_question_too_large",
            correlation_id=get_correlation_id(),
            question_bytes=error.question_bytes,
            max_input_bytes=error.max_input_bytes,
        )
        raise HTTPException(
            status_code=400,
            detail=(
                "Question exceeds the configured embedding input limit of "
                f"{error.max_input_bytes} bytes."
            ),
        ) from error
    retriever = build_retriever(
        request.search_mode, embedding_client, vector_store, lexical_search_store
    )
    try:
        matches = await retriever.retrieve(
            request.question,
            filters=filters or None,
            max_results=request.max_results,
        )
    except EmbeddingLimitExceededError as error:
        raise HTTPException(
            status_code=429,
            detail="Configured embedding usage limit exceeded.",
        ) from error
    except RateLimitError as error:
        raise HTTPException(
            status_code=429,
            detail="Embedding provider rate limit exceeded. Retry shortly.",
        ) from error
    assessment = assess_retrieval(matches, request.search_mode)
    warnings = ["No chunks matched the supplied metadata filters."] if filters and not matches else []
    warnings.extend(assessment.warnings)

    results = [
        ResultItem(
            chunk_id=match.record.chunk_id,
            document_id=match.record.document_id,
            title=match.record.title,
            product=match.record.product,
            document_type=match.record.document_type,
            version=match.record.version,
            section=match.record.section,
            page=match.record.page,
            score=match.score,
            extraction_method=match.record.extraction_method,
            text=match.record.text,
        )
        for match in matches
    ]

    answer: str | None = None
    if request.include_answer and settings.synthesis_enabled:
        if not matches:
            answer = NO_EVIDENCE_ANSWER
        else:
            evidence_context = await EvidenceContextBuilder(vector_store).prepare(matches)
            synthesis_result = await synthesize_answer(
                question=request.question,
                matches=matches,
                evidence_context=evidence_context,
                llm_client=llm_client,
                max_output_tokens=settings.synthesis_max_output_tokens,
                timeout_seconds=settings.synthesis_timeout_seconds,
            )
            answer = synthesis_result.answer
            if synthesis_result.warning:
                warnings.append(synthesis_result.warning)

    logger.info(
        "knowledge_query_completed",
        result_count=len(results),
        search_mode=request.search_mode,
        confidence=assessment.confidence,
        metadata_filters_applied=bool(filters),
        warnings_count=len(warnings),
        answer_synthesized=answer is not None and answer != NO_EVIDENCE_ANSWER,
    )

    return QueryResponse(
        question=request.question,
        filters=response_filters,
        search_mode=request.search_mode,
        results=results if request.include_results else [],
        answer=answer,
        confidence=assessment.confidence,
        warnings=warnings,
    )
