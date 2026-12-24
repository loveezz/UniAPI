"""Пакетный импорт с отчётом и точками сохранения."""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, StatementError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.types import schema
from app.services.crud import values
from generated import domain, entities
from generated.models import models


@dataclass
class ImportResult:
    """Сводка и номера строк, начиная с первой строки данных."""

    total: int = 0
    imported: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[dict[str, Any]] = field(default_factory=list)


def rows(path: Path, size: int) -> Iterator[Any]:
    """CSV читается блоками, XLSX построчно, JSON как массив."""
    ext = path.suffix.lower()[1:]
    if ext not in domain["import"]["supported_formats"]:
        raise ValueError("Формат отключён или не поддерживается")
    if ext == "json":
        records = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(records, list):
            raise ValueError("Ожидается массив объектов")
        yield from records
    elif ext == "csv":
        import pandas as pd

        with pd.read_csv(
            path, dtype=str, keep_default_na=False, chunksize=size, encoding="utf-8-sig"
        ) as reader:
            for frame in reader:
                yield from frame.to_dict("records")
    else:
        from openpyxl import load_workbook

        book = load_workbook(path, read_only=True, data_only=True)
        try:
            stream = book.active.values
            keys = next(stream, ())
            for row in stream:
                yield dict(zip(keys, row, strict=True))
        finally:
            book.close()


async def import_data(
    file_path: str, entity_name: str, db: AsyncSession
) -> ImportResult:
    """Импорт в транзакции вызывающего кода. Уникальные конфликты пропускаются."""
    cfg = domain["import"]
    e = entities[entity_name]
    create = getattr(
        import_module("generated.schemas." + entity_name), e["class_name"] + "Create"
    )
    if e["owner_field"]:
        create = schema(e, "Import")
    result = ImportResult()
    if db.get_bind().dialect.name == "sqlite":
        # В legacy-режиме sqlite3 SAVEPOINT до BEGIN может зафиксировать данные.
        conn = await db.connection()
        raw = await conn.get_raw_connection()
        if (
            raw.driver_connection is not None
            and not raw.driver_connection.in_transaction
        ):
            await db.execute(text("BEGIN"))
    for row in rows(Path(file_path), cfg["batch_size"]):
        result.total += 1
        duplicate = False
        try:
            if isinstance(row, dict):
                row = {k: v for k, v in row.items() if v not in ("", None)}
                for k, v in row.items():
                    if e["columns"].get(k, {}).get("type") == "json" and isinstance(
                        v, str
                    ):
                        row[k] = json.loads(v)
            data = await values(e, create.model_validate(row))
            async with db.begin_nested():
                db.add(models[entity_name](**data))
                await db.flush()
            result.imported += 1
            continue
        except ValidationError as err:
            reason = str(err.errors(include_input=False, include_url=False))
        except (HTTPException, ValueError) as err:
            reason = str(err)
        except (IntegrityError, DataError, StatementError) as err:
            code = getattr(err.orig, "sqlstate", None)
            msg = str(err.orig).split(":")[0]
            duplicate = code == "23505" or msg.startswith("UNIQUE constraint")
            reason = (
                "Дубликат"
                if duplicate
                else {
                    "23503": "Неверный внешний ключ",
                    "23514": "Нарушение CHECK",
                    "23502": "Обязательное поле",
                }.get(str(code), msg)
            )
        if duplicate:
            result.skipped += 1
        else:
            result.failed += 1
        if cfg["error_report"]:
            result.errors.append({"row": result.total, "reason": reason})
    return result
