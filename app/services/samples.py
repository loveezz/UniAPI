"""Примеры заполнения и фикстуры CRUD."""

from datetime import date
from importlib import import_module
from secrets import token_urlsafe
from typing import Any

import sqlalchemy as sa

from app.database import async_session
from app.dependencies import auth
from app.models.base import Base
from app.services.crud import values
from generated import entities
from generated.models import models


def sample(name: str, refs: dict[str, int], suffix: str) -> dict[str, Any]:
    """Типовые значения. Для особых CHECK задайте seed в конфигурации."""
    e = entities[name]
    result: dict[str, Any] = {}
    for f in e["fields"]:
        v: Any
        k = f["name"]
        if f["hidden"] or f["primary_key"] or f["default"] is not None or f["nullable"]:
            continue
        if f["foreign_key"]:
            v = refs[f["foreign_key"].split(".")[0]]
        elif f["type"] == "enum":
            v = f["enum_values"][0]
        else:
            v = {
                "integer": 1,
                "bigint": 1,
                "float": 1.5,
                "decimal": "1",
                "boolean": True,
                "date": str(date.today()),
                "datetime": "2025-01-01T10:00:00",
                "json": {},
            }.get(f["type"].split("(")[0], suffix + "-" + name)
            if k == "email":
                v = suffix + "@example.org"
            elif f["type"].startswith("string"):
                v = str(v)[: int(f["type"][7:-1])]
        result[k] = v
    if e["seed"]:
        result.update(e["seed"][0])
    if e["is_auth_entity"]:
        result["password"] = token_urlsafe(18)
    return result


async def seed_entities(names: list[str]) -> None:
    """Пропускает непустые таблицы и выводит одноразово сгенерированный пароль."""
    by = {entities[n]["table_name"]: n for n in names}
    refs: dict[str, int] = {}
    accounts = []
    async with async_session.begin() as db:
        for table in Base.metadata.sorted_tables:
            if table.name not in by:
                continue
            n = by[table.name]
            e = entities[n]
            obj = await db.scalar(sa.select(models[n]).limit(1))
            if obj is None:
                if e["account_table"] and not auth["enabled"]:
                    continue
                if any(
                    f["foreign_key"]
                    and not f["nullable"]
                    and f["foreign_key"].split(".")[0] not in refs
                    for f in e["fields"]
                ):
                    continue
                create = getattr(
                    import_module("generated.schemas." + n), e["class_name"] + "Create"
                )
                for row in e["seed"] or [{}]:
                    data = sample(n, refs, "demo") | row
                    if e["is_auth_entity"]:
                        if "role" in e["columns"]:
                            data.setdefault(
                                "role",
                                next(
                                    (
                                        k
                                        for k, v in auth["permissions"].items()
                                        if "*" in v
                                    ),
                                    e["columns"]["role"]["default"],
                                ),
                            )
                        accounts.append((data[auth["login_field"]], data["password"]))
                    obj = models[n](**await values(e, create.model_validate(data)))
                    db.add(obj)
                    await db.flush()
            refs[table.name] = getattr(obj, e["pk"])
    for login, password in accounts:
        print(f"Логин {login} | Пароль {password}")
