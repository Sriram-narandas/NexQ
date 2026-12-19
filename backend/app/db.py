"""Async PostgreSQL connection pool lifecycle and FastAPI dependency."""

from __future__ import annotations

import logging
import socket
from collections.abc import AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.config import get_settings

logger = logging.getLogger("nexq.db")

_pool: AsyncConnectionPool | None = None
_last_db_error: str | None = None
_db_target: str = "unconfigured"


def _normalize_conninfo(raw_url: str) -> tuple[str, dict[str, object], str]:
    cleaned = raw_url.strip().strip('"').strip("'")
    parts = urlsplit(cleaned)
    host = parts.hostname or ""
    port = parts.port or 5432
    dbname = parts.path.lstrip("/") or "postgres"
    target = f"{host}:{port}/{dbname}"

    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    is_supabase = host.endswith(".supabase.co") or host.endswith(".supabase.com")
    if is_supabase and "sslmode" not in query:
        query["sslmode"] = "require"

    normalized_url = urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
    )

    kwargs: dict[str, object] = {
        "row_factory": dict_row,
        "prepare_threshold": None,
        "connect_timeout": 10,
    }

    # Prefer IPv4 on cloud hosts without outbound IPv6 (e.g. Render free tier).
    if is_supabase and host:
        try:
            infos = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
            if infos:
                kwargs["hostaddr"] = infos[0][4][0]
        except OSError as exc:
            logger.warning("IPv4 lookup failed for %s: %s", host, exc)

    return normalized_url, kwargs, target


def get_db_diagnostics() -> dict[str, str | None]:
    return {
        "target": _db_target,
        "last_error": _last_db_error,
    }


async def _check_connection(conn: AsyncConnection) -> None:
    global _last_db_error
    try:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1")
        _last_db_error = None
    except Exception as exc:
        _last_db_error = f"{type(exc).__name__}: {exc}"
        raise


async def init_pool() -> AsyncConnectionPool:
    global _pool, _db_target, _last_db_error
    if _pool is None:
        settings = get_settings()
        conninfo, kwargs, target = _normalize_conninfo(settings.DATABASE_URL)
        _db_target = target
        logger.info("Initializing DB pool for %s (min=%s max=%s)", target, settings.DB_POOL_MIN_SIZE, settings.DB_POOL_MAX_SIZE)
        _pool = AsyncConnectionPool(
            conninfo=conninfo,
            min_size=settings.DB_POOL_MIN_SIZE,
            max_size=settings.DB_POOL_MAX_SIZE,
            timeout=10.0,
            open=False,
            kwargs=kwargs,
            check=_check_connection,
        )
        try:
            await _pool.open(wait=True, timeout=10.0)
            _last_db_error = None
            logger.info("DB pool connected successfully to %s", target)
        except Exception as exc:
            _last_db_error = f"{type(exc).__name__}: {exc}"
            logger.error("DB pool initial connection to %s failed: %s", target, _last_db_error)
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> AsyncConnectionPool:
    if _pool is None:
        raise RuntimeError("Database connection pool has not been initialized.")
    return _pool


async def get_db() -> AsyncIterator[AsyncConnection]:
    global _last_db_error
    pool = get_pool()
    try:
        async with pool.connection() as conn:
            yield conn
    except Exception as exc:
        _last_db_error = f"{type(exc).__name__}: {exc}"
        raise
