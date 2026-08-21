from collections.abc import Awaitable, Callable

import structlog
from fastapi import APIRouter, Depends, Response, status

from ..dependencies import get_database_check

router = APIRouter()
logger = structlog.get_logger(__name__)


@router.get("/healthz")
async def healthz(
    response: Response,
    check: Callable[[], Awaitable[bool]] = Depends(get_database_check),
) -> dict[str, str]:
    try:
        await check()
    except Exception:
        logger.warning("health_check", status="unhealthy")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unhealthy", "database": "unreachable"}
    logger.info("health_check", status="ok")
    return {"status": "ok", "database": "ok"}
