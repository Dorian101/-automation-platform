from contextvars import ContextVar
from dataclasses import dataclass
from time import perf_counter

import psycopg
from psycopg_pool import AsyncConnectionPool, ConnectionPool

from app.core.config import Config


@dataclass
class QueryStats:
    count: int = 0
    seconds: float = 0


query_stats = ContextVar("query_stats", default=None)


class _TimedCursor(psycopg.Cursor):
    def _measure(self, operation, *args, **kwargs):
        stats = query_stats.get()
        if stats is None:
            return operation(*args, **kwargs)
        start = perf_counter()
        try:
            return operation(*args, **kwargs)
        finally:
            stats.count += 1
            stats.seconds += perf_counter() - start

    def execute(self, *args, **kwargs):
        return self._measure(super().execute, *args, **kwargs)

    def executemany(self, *args, **kwargs):
        return self._measure(super().executemany, *args, **kwargs)


class Database:
    def __init__(self) -> None:
        self._min_size = Config.DB_POOL_MIN_SIZE
        self._max_size = Config.DB_POOL_MAX_SIZE
        self._async_size = min(8, self._max_size // 2, self._max_size - self._min_size)
        self._max_size -= self._async_size
        self.session_pool: AsyncConnectionPool | None = None
        self._pool: ConnectionPool | None = None

    async def session_connections(self, app):
        if not self._async_size:
            yield
            return

        async with AsyncConnectionPool(
            conninfo=_conninfo(),
            min_size=0,
            max_size=self._async_size,
            timeout=Config.DB_POOL_TIMEOUT_SECONDS,
            kwargs={"autocommit": True},
            open=False,
        ) as pool:
            self.session_pool = pool
            try:
                yield
            finally:
                self.session_pool = None

    def connect(self):
        """Return a connection borrowed from the pool, opened on first use.

        Raises ``PoolTimeout`` when no connection is free within
        ``DB_POOL_TIMEOUT_SECONDS``, so a request that cannot be served fails
        fast rather than hanging the event loop on a full pool.
        """
        return self._get_pool().connection(timeout=Config.DB_POOL_TIMEOUT_SECONDS)

    def close(self) -> None:
        """Close the pool, returning every connection to the server."""
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def _get_pool(self) -> ConnectionPool:
        if self._pool is None:
            self._pool = ConnectionPool(
                conninfo=_conninfo(),
                min_size=self._min_size,
                max_size=self._max_size,
                kwargs={"cursor_factory": _TimedCursor},
                open=True,
            )

        return self._pool


def _conninfo() -> str:
    return psycopg.conninfo.make_conninfo(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        dbname=Config.DB_NAME,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
    )
