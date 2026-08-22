import structlog
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ..dependencies import get_embedding_client, get_lexical_search_store, get_vector_store
from ..embeddings.client import EmbeddingClient
from ..retrieval.factory import build_retriever
from ..retrieval.mode import DEFAULT_SEARCH_MODE, SearchMode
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
) -> QueryResponse:
    response_filters = request.filters or Filters()
    filters = response_filters.model_dump(exclude_none=True)
    retriever = build_retriever(
        request.search_mode, embedding_client, vector_store, lexical_search_store
    )
    matches = await retriever.retrieve(
        request.question,
        filters=filters or None,
        max_results=request.max_results,
    )
    warnings = ["No chunks matched the supplied metadata filters."] if filters and not matches else []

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

    logger.info(
        "knowledge_query_completed",
        result_count=len(results),
        search_mode=request.search_mode,
        metadata_filters_applied=bool(filters),
        warnings_count=len(warnings),
    )

    return QueryResponse(
        question=request.question,
        filters=response_filters,
        search_mode=request.search_mode,
        results=results,
        answer=None,
        confidence=_confidence(results),
        warnings=warnings,
    )


def _confidence(results: list[ResultItem]) -> str:
    """Placeholder threshold on top-result score alone; ticket 09 replaces this with the full
    score-spread + OCR-awareness formula from the spec's confidence model."""
    if not results:
        return "LOW"
    top_score = results[0].score
    if top_score >= 0.8:
        return "HIGH"
    if top_score >= 0.5:
        return "MEDIUM"
    return "LOW"
