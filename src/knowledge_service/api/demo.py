from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


STATIC_DIRECTORY = Path(__file__).resolve().parent.parent / "demo_static"

router = APIRouter()


@router.get("/demo", include_in_schema=False)
async def demo_console() -> FileResponse:
    return FileResponse(STATIC_DIRECTORY / "index.html")


def configure_demo_static_assets(app: FastAPI) -> None:
    app.mount(
        "/demo/assets",
        StaticFiles(directory=STATIC_DIRECTORY),
        name="demo-assets",
    )
