import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


class FakeDatabase:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.opened = False
        self.closed = False

    async def open(self) -> None:
        self.opened = True

    async def close(self) -> None:
        self.closed = True

    async def ping(self) -> None:
        if self.error:
            raise self.error


def make_client(db: FakeDatabase) -> TestClient:
    settings = Settings(database_url="postgresql://unused")
    return TestClient(create_app(settings=settings, db=db))


def test_liveness_ignores_database():
    with make_client(FakeDatabase(error=psycopg.OperationalError("down"))) as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_when_database_reachable():
    with make_client(FakeDatabase()) as client:
        response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["checks"] == {"postgres": "ok"}


@pytest.mark.parametrize(
    "error",
    [psycopg.OperationalError("password=secret host=db"), OSError("connection refused")],
)
def test_not_ready_when_database_down_and_no_details_leak(error):
    with make_client(FakeDatabase(error=error)) as client:
        response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert "secret" not in response.text


def test_lifespan_opens_and_closes_database():
    db = FakeDatabase()
    with make_client(db):
        assert db.opened
    assert db.closed
