"""Explicit PostgreSQL configuration; SQLite remains a separate legacy adapter."""

from __future__ import annotations

import os

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def postgres_engine(url: str | None = None) -> AsyncEngine:
    configured = url or os.environ.get("POSTGRES_URL")
    if not configured:
        raise ValueError("POSTGRES_URL is required for PostgreSQL")
    parsed = make_url(configured)
    if parsed.drivername != "postgresql+asyncpg":
        raise ValueError("POSTGRES_URL must use postgresql+asyncpg")
    return create_async_engine(parsed, pool_pre_ping=True)
