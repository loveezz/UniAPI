"""Общие операции для сгенерированных маршрутов."""

from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.database import get_db
from app.dependencies import allowed, auth, get_current_user, identity, permissions
from app.models.types import field_type
from app.services.auth_service import hash_password
from app.utils.validators import Data
from generated.models import models


def authorize(user: Any, e: Data, action: str, row: Any = None) -> None:
    """Проверить операцию над конкретным объектом."""
    if not allowed(user, e, action, row):
        raise HTTPException(403, "Недостаточно прав")


async def values(e: Data, item: Any) -> Data:
    """Подготовить значения для записи, включая хеш пароля."""
    data: Data = item.model_dump(exclude_unset=True)
    if e["is_auth_entity"] and "password" in data:
        data[auth["password_field"]] = await run_in_threadpool(
            hash_password, data.pop("password")
        )
    return data


async def fetch(db: AsyncSession, e: Data, pk: int) -> Any:
    """Возвращает найденную запись или 404."""
    obj = await db.get(models[e["name"]], pk)
    if obj is None:
        raise HTTPException(404, "Запись не найдена")
    return obj


async def listing(
    db: AsyncSession,
    e: Data,
    user: Any,
    params: Any,
    skip: int,
    limit: int,
    q: str,
    sort: str,
) -> Data:
    """Отбор, поиск и стабильная постраничная сортировка."""
    authorize(user, e, "list")
    model = models[e["name"]]
    ui = e["ui"]
    stmt = sa.select(model)
    if not {"read", "*"}.intersection(permissions(user)):
        stmt = stmt.where(getattr(model, e["owner_field"]) == identity(user))
    if q and ui["search_fields"]:
        stmt = stmt.where(
            sa.or_(
                *(
                    sa.cast(getattr(model, k), sa.String).icontains(q, autoescape=True)
                    for k in ui["search_fields"]
                )
            )
        )
    for k in ui["list_filters"]:
        if params.get(k):
            _, typ, _ = field_type(e, e["columns"][k])
            try:
                value = TypeAdapter(typ).validate_python(params[k])
            except ValidationError:
                raise HTTPException(422, f"Ошибка фильтра {k}") from None
            stmt = stmt.where(getattr(model, k) == value)
    total = await db.scalar(sa.select(sa.func.count()).select_from(stmt.subquery()))
    key = sort.removeprefix("-") or e["pk"]
    if key not in [e["pk"], *ui["sort_fields"]]:
        raise HTTPException(422, "Недопустимая сортировка")
    col = getattr(model, key)
    stmt = stmt.order_by(
        col.desc() if sort.startswith("-") else col, getattr(model, e["pk"])
    )
    return dict(
        items=(await db.scalars(stmt.offset(skip).limit(limit))).all(),
        total=total,
        skip=skip,
        limit=limit,
    )


def build_router(
    e: Data, Create: Any, Update: Any, Response: Any, Page: Any
) -> APIRouter:
    """Привязывает типизированные запросы и ответы к сущности."""
    model = models[e["name"]]
    router = APIRouter(prefix="/" + e["table_name"], tags=[e["label_plural"]])
    filters = [
        dict(name=k, required=False, schema={"type": "string"}, **{"in": "query"})
        for k in e["ui"]["list_filters"]
    ]

    if "list" in e["crud"]:

        @router.get("/", response_model=Page, openapi_extra={"parameters": filters})
        async def index(
            request: Request,
            skip: int = Query(0, ge=0),
            limit: int = Query(20, ge=1, le=200),
            q: str = "",
            sort: str = "",
            db: AsyncSession = Depends(get_db),
            user: Any = Depends(get_current_user),
        ) -> Any:
            """Список. Минус перед именем поля задаёт убывание."""
            return await listing(
                db, e, user, request.query_params, skip, limit, q, sort
            )

    if "detail" in e["crud"]:

        @router.get("/{item_id}", response_model=Response)
        async def detail(
            item_id: int,
            db: AsyncSession = Depends(get_db),
            user: Any = Depends(get_current_user),
        ) -> Any:
            """Детали записи."""
            obj = await fetch(db, e, item_id)
            authorize(user, e, "detail", obj)
            return obj

    if "create" in e["crud"]:

        @router.post("/", response_model=Response, status_code=201)
        async def create(
            item: Create,
            db: AsyncSession = Depends(get_db),
            user: Any = Depends(get_current_user),
        ) -> Any:
            """Создать запись."""
            authorize(user, e, "create")
            data = await values(e, item)
            if (
                auth["enabled"]
                and e["owner_field"]
                and (
                    e["owner_field"] not in data
                    or not {"*", "create"}.intersection(permissions(user))
                )
            ):
                data[e["owner_field"]] = identity(user)
            obj = model(**data)
            db.add(obj)
            await db.flush()
            return obj

    if "update" in e["crud"]:

        @router.put("/{item_id}", response_model=Response)
        async def update(
            item_id: int,
            item: Update,
            db: AsyncSession = Depends(get_db),
            user: Any = Depends(get_current_user),
        ) -> Any:
            """Изменить переданные поля."""
            obj = await fetch(db, e, item_id)
            authorize(user, e, "update", obj)
            data = await values(e, item)
            if e["owner_field"] in data and not {"*", "update"}.intersection(
                permissions(user)
            ):
                raise HTTPException(403)
            for k, v in data.items():
                setattr(obj, k, v)
            await db.flush()
            return obj

    if "delete" in e["crud"]:

        @router.delete("/{item_id}", status_code=204)
        async def delete(
            item_id: int,
            db: AsyncSession = Depends(get_db),
            user: Any = Depends(get_current_user),
        ) -> None:
            """Удалить по ключу."""
            obj = await fetch(db, e, item_id)
            authorize(user, e, "delete", obj)
            await db.delete(obj)
            await db.flush()

    return router
