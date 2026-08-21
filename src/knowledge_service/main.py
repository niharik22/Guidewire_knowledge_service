from fastapi import FastAPI

from .api.health import router as health_router
from .config.settings import get_settings
from .db import create_engine
from .logging import CorrelationIdMiddleware, configure_logging


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title="Knowledge Service")
    app.state.engine = create_engine(settings.database_url)
    app.add_middleware(CorrelationIdMiddleware)
    app.include_router(health_router)
    return app


app = create_app()
