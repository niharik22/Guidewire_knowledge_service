from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


class PgvectorUnavailableError(RuntimeError):
    """Raised when Postgres is reachable but the vector extension is not enabled."""


def create_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(database_url, pool_pre_ping=True)


async def check_connection(engine: AsyncEngine) -> bool:
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
        pgvector_enabled = await conn.scalar(
            text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        )
    if not pgvector_enabled:
        raise PgvectorUnavailableError("pgvector extension is not enabled")
    return True
