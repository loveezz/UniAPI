import pytest
from openpyxl import Workbook

from app.database import async_session
from app.services.import_service import import_data
from generated import entities


@pytest.mark.skipif("category" not in entities, reason="Пример магазина")
def test_formats(client, tmp_path):
    import asyncio

    async def run():
        for ext, content in [
            ("csv", "name\nA\nA\n"),
            ("json", '[{"name":"B"},{}]'),
            ("xlsx", ""),
        ]:
            path = tmp_path / ("data." + ext)
            if ext == "xlsx":
                book = Workbook()
                book.active.append(["name"])
                book.active.append(["C"])
                book.save(path)
            else:
                path.write_text(content)
            async with async_session.begin() as db:
                result = await import_data(str(path), "category", db)
            assert result.imported == 1
            assert result.skipped == int(ext == "csv")
            assert result.failed == int(ext == "json")
            assert result.total == result.imported + result.skipped + result.failed

    asyncio.run(run())
