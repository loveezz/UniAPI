from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings

sqlite = settings.database_url.startswith("sqlite")
options: dict[str, Any] = (
    {"poolclass": NullPool}
    if sqlite
    else {"pool_size": settings.db_pool_size, "max_overflow": settings.db_max_overflow}
)
engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    **({} if ":memory:" in settings.database_url else options),
)
if sqlite:

    @event.listens_for(engine.sync_engine, "connect")
    def enable_fk(connection: Any, _: Any) -> None:
        """SQLite требует включать проверку на каждом соединении."""
        connection.execute("PRAGMA foreign_keys=ON")


async_session = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """Одна транзакция на запрос."""
    async with async_session.begin() as session:
        yield session
