"""Real Postgres for repository tests (AGENTS.md: don't mock SQL). Needs Docker.

Run with: .venv/Scripts/python -m pytest -m integration
"""

from datetime import timedelta
from pathlib import Path

import pytest
from psycopg_pool import AsyncConnectionPool
from testcontainers.community.postgres import PostgresContainer

from app.conversations.repository import ConversationRepository

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def pytest_collection_modifyitems(items):
    for item in items:
        if "tests/integration" in item.nodeid.replace("\\", "/"):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url():
    with PostgresContainer("pgvector/pgvector:pg17", driver=None) as pg:
        url = pg.get_connection_url()
        import psycopg

        with psycopg.connect(url, autocommit=True) as conn:
            for path in sorted(MIGRATIONS.glob("*.up.sql")):
                conn.execute(path.read_text(encoding="utf-8"))
        yield url


@pytest.fixture
async def pool(database_url):
    async with AsyncConnectionPool(database_url, min_size=1, max_size=5, open=False) as p:
        await p.open(wait=True)
        async with p.connection() as conn:
            await conn.execute(
                "TRUNCATE conversations, messages, agent_runs RESTART IDENTITY CASCADE"
            )
        yield p


@pytest.fixture
def repo(pool):
    return ConversationRepository(pool, stale_after=timedelta(seconds=45))
