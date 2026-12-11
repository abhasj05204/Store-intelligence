"""Run PostgreSQL migrations through an explicit database URL."""

from __future__ import annotations

import asyncio
import os

from alembic import context
from sqlalchemy.engine import Connection, make_url

from services.api.src.app.db.engine import postgres_engine
from services.api.src.app.db.schema import metadata


def database_url() -> str:
    url = os.environ.get("POSTGRES_URL")
    if not url or make_url(url).drivername != "postgresql+asyncpg":
        raise ValueError("POSTGRES_URL must be an explicit postgresql+asyncpg URL")
    return url


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def online() -> None:
    engine = postgres_engine(database_url())
    try:
        async with engine.connect() as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(
        url=database_url(),
        target_metadata=metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(online())
