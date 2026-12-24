import asyncio

from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import configure_mappers

from alembic import context
from app.config import settings
from app.models.base import Base
from generated.models import models

configure_mappers()
assert models


def migrate(connection: Connection) -> None:
    """Применить миграции к выбранному подключению."""
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run() -> None:
    """Подключение для генерации или обновления схемы."""
    engine = create_async_engine(
        context.config.attributes.get("url", settings.database_url)
    )
    async with engine.connect() as conn:
        await conn.run_sync(migrate)
    await engine.dispose()


asyncio.run(run())
