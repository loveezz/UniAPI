from collections.abc import Callable
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.auth_service import subject
from generated import domain, entities
from generated.models import models

auth = domain["auth"]


def anonymous() -> None:
    """Не объявлять Bearer в OpenAPI для открытого приложения."""
    return None


bearer = HTTPBearer(auto_error=False) if auth["enabled"] else anonymous


async def resolve(token: str, kind: str, db: AsyncSession) -> Any:
    """Повторно проверяет активность и текущую роль через БД."""
    user = await db.get(models[auth["entity"]], subject(token, kind))
    if not user or not getattr(user, "is_active", True):
        raise HTTPException(401, "Требуется вход")
    return user


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
    cred: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> Any:
    """Для HTML доступен также HttpOnly cookie."""
    if not auth["enabled"]:
        return None
    return await resolve(
        cred.credentials if cred else request.cookies.get("access", ""), "access", db
    )


def require_role(*roles: str) -> Callable[..., Any]:
    """Зависимость проверки роли."""

    def check(user: Any = Depends(get_current_user)) -> Any:
        if auth["enabled"] and getattr(user, "role", None) not in roles:
            raise HTTPException(403)
        return user

    return check


def permissions(user: Any) -> list[str]:
    """Список разрешений пользователя."""
    if not auth["enabled"]:
        return ["*"]
    return auth["permissions"].get(getattr(user, "role", "user"), [])


def identity(user: Any) -> int:
    """Значение ключа авторизованного пользователя."""
    return int(getattr(user, entities[auth["entity"]]["pk"]))


def allowed(user: Any, e: dict[str, Any], action: str, row: Any = None) -> bool:
    """Управление аккаунтами доступно только с полным доступом."""
    if action not in e["crud"]:
        return False
    if action in ("list", "detail"):
        action = "read"
    grants = permissions(user)
    if "*" in grants:
        return True
    if e["is_auth_entity"]:
        return False
    if action in grants:
        return True
    owner = e["owner_field"]
    return bool(
        owner
        and action + "_own" in grants
        and (row is None or getattr(row, owner) == identity(user))
    )
