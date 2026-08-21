from collections.abc import Awaitable, Callable

import structlog
from fastapi.testclient import TestClient

from knowledge_service.db import PgvectorUnavailableError
from knowledge_service.dependencies import get_database_check
from knowledge_service.main import create_app


def _client_with_db_check(check: Callable[[], Awaitable[bool]]) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_database_check] = lambda: check
    return TestClient(app)


async def _healthy() -> bool:
    return True


async def _unhealthy() -> bool:
    raise ConnectionError("database unreachable")


async def _pgvector_unavailable() -> bool:
    raise PgvectorUnavailableError("pgvector extension is not enabled")


def test_healthz_reports_ok_when_the_database_is_reachable() -> None:
    client = _client_with_db_check(_healthy)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "pgvector": "ok"}


def test_healthz_reports_unavailable_when_the_database_is_unreachable() -> None:
    client = _client_with_db_check(_unhealthy)

    response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json()["status"] == "unhealthy"


def test_healthz_reports_pgvector_when_the_extension_is_unavailable() -> None:
    client = _client_with_db_check(_pgvector_unavailable)

    response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {"status": "unhealthy", "database": "ok", "pgvector": "unavailable"}


def test_healthz_response_carries_a_correlation_id_header() -> None:
    client = _client_with_db_check(_healthy)

    response = client.get("/healthz")

    assert "x-request-id" in response.headers


def test_healthz_echoes_a_supplied_correlation_id() -> None:
    client = _client_with_db_check(_healthy)

    response = client.get("/healthz", headers={"x-request-id": "test-correlation-id"})

    assert response.headers["x-request-id"] == "test-correlation-id"


def test_healthz_emits_a_structured_log_for_the_check_result() -> None:
    client = _client_with_db_check(_healthy)

    with structlog.testing.capture_logs() as captured:
        client.get("/healthz")

    assert any(event.get("event") == "health_check" for event in captured)


def test_healthz_logs_a_warning_when_the_database_is_unreachable() -> None:
    client = _client_with_db_check(_unhealthy)

    with structlog.testing.capture_logs() as captured:
        client.get("/healthz")

    [health_event] = [e for e in captured if e.get("event") == "health_check"]
    assert health_event["log_level"] == "warning"
