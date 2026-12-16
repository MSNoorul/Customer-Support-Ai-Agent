from typing import Protocol

from psycopg_pool import AsyncConnectionPool


class Database(Protocol):
    async def open(self) -> None: ...
    async def close(self) -> None: ...
    async def ping(self) -> None: ...


class PostgresDatabase:
    """Connection pool for the aisupport database (conversations, runs, knowledge base)."""

    def __init__(self, url: str) -> None:
        self._pool = AsyncConnectionPool(url, min_size=1, max_size=10, open=False)

    @property
    def pool(self) -> AsyncConnectionPool:
        return self._pool

    async def open(self) -> None:
        # wait=False: start even if Postgres is still booting; /readyz reports the real state.
        await self._pool.open(wait=False)

    async def close(self) -> None:
        await self._pool.close()

    async def ping(self) -> None:
        async with self._pool.connection(timeout=2.0) as conn:
            await conn.execute("SELECT 1")
