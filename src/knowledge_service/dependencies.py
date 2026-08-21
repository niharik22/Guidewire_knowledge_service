from collections.abc import Awaitable, Callable

from fastapi import Request

from .db import check_connection


def get_database_check(request: Request) -> Callable[[], Awaitable[bool]]:
    """Dependency seam: tests override this to fake DB reachability without a real database."""
    engine = request.app.state.engine

    async def _check() -> bool:
        return await check_connection(engine)

    return _check
