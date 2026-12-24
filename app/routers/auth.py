from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, create_model
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.database import get_db
from app.dependencies import auth, identity, resolve
from app.models.types import schema
from app.services.auth_service import issue, verify
from app.services.crud import values
from generated import entities
from generated.models import models

router = APIRouter(prefix="/auth", tags=["Авторизация"])
e = entities[auth["entity"]]
model = models[e["name"]]
login_key = auth["login_field"]
login_fields: dict[str, Any] = {
    "password": (str, Field(max_length=72)),
    login_key: (str, ...),
}
Login: Any = create_model("Login", **login_fields)


def tokens(response: Response, user: Any) -> dict[str, str]:
    """Установить HttpOnly cookie и вернуть Bearer для API."""
    access = issue(identity(user), "access")
    for key, value, age in [
        ("access", access, 1200),
        ("refresh", issue(identity(user), "refresh"), 604800),
    ]:
        response.set_cookie(
            key,
            value,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
            max_age=age,
        )
    return dict(access_token=access, token_type="bearer")


if auth["registration"]:
    Register: Any = schema(e, "Register", True)

    @router.post("/register", status_code=201)
    async def register(
        item: Register, db: AsyncSession = Depends(get_db)
    ) -> dict[str, bool]:
        """Роль и активность назначаются сервером."""
        db.add(model(**await values(e, item)))
        await db.flush()
        return {"registered": True}


@router.post("/login")
async def login(
    item: Login, response: Response, db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    """Проверка логина и пароля."""
    user = await db.scalar(
        select(model).where(getattr(model, login_key) == getattr(item, login_key))
    )
    if not user or not await run_in_threadpool(
        verify, item.password, getattr(user, auth["password_field"])
    ):
        raise HTTPException(401, "Неверный логин или пароль")
    if not getattr(user, "is_active", True):
        raise HTTPException(403, "Аккаунт заблокирован")
    return tokens(response, user)


@router.post("/refresh")
async def refresh(
    request: Request, response: Response, db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    """Обновление с повторной проверкой аккаунта."""
    return tokens(
        response, await resolve(request.cookies.get("refresh", ""), "refresh", db)
    )


@router.post("/logout")
async def logout(response: Response) -> dict[str, bool]:
    """Очистить cookie браузера."""
    response.delete_cookie("access")
    response.delete_cookie("refresh")
    return {"ok": True}
