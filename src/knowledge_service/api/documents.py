from dataclasses import asdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from ..dependencies import get_ingestion_job_manager
from ..ingestion.jobs import (
    IngestionJobManager,
    InvalidProductError,
    ProductNotFoundError,
)

router = APIRouter()


class DocumentsRequest(BaseModel):
    product: str


class DocumentsResponse(BaseModel):
    product: str
    status: Literal["accepted"]
    job_id: str
    documents_queued: int | None


@router.post("/v1/knowledge/documents", status_code=status.HTTP_202_ACCEPTED)
async def ingest_documents(
    request: DocumentsRequest,
    job_manager: IngestionJobManager = Depends(get_ingestion_job_manager),
) -> DocumentsResponse:
    try:
        return DocumentsResponse(**asdict(job_manager.accept(request.product)))
    except InvalidProductError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="product must name one direct corpus directory.",
        ) from error
    except ProductNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No configured documentation corpus exists for this product.",
        ) from error
