import shutil
import subprocess
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from knowledge_service.main import create_app


async def test_demo_console_and_static_assets_are_served_by_the_api() -> None:
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        page = await client.get("/demo")
        stylesheet = await client.get("/demo/assets/demo.css")
        script = await client.get("/demo/assets/demo.js")

    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert 'action="/v1/knowledge/query"' not in page.text
    assert 'id="question"' in page.text
    assert 'id="search-mode"' in page.text
    assert 'id="include-answer"' in page.text
    assert "QUSAR" in page.text
    assert "OPENROUTER_API_KEY" not in page.text

    assert stylesheet.status_code == 200
    assert stylesheet.headers["content-type"].startswith("text/css")
    assert script.status_code == 200
    assert script.headers["content-type"].startswith(("text/javascript", "application/javascript"))


async def test_demo_client_uses_the_existing_query_contract_without_a_version_filter() -> None:
    app = create_app()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        script = await client.get("/demo/assets/demo.js")
        contract = await client.get("/demo/assets/demo_contract.js")

    assert script.status_code == 200
    assert contract.status_code == 200
    assert 'fetch("/v1/knowledge/query"' in script.text
    assert "max_results: 8" in contract.text
    assert "include_results: true" in contract.text
    assert 'product: "PolicyCenter"' in contract.text
    assert "version:" not in contract.text
    assert "console." not in script.text


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required for browser client tests")
def test_demo_browser_client_contract() -> None:
    test_path = Path(__file__).parent.parent / "demo" / "test_demo_contract.mjs"

    completed = subprocess.run(
        ["node", "--test", str(test_path)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 0, completed.stderr
