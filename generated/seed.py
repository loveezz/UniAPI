"""Данные для локальной разработки."""

from app.services.samples import seed_entities


async def seed() -> None:
    """Заполнить пустые таблицы в порядке зависимостей."""
    await seed_entities(["category", "product", "user"])
