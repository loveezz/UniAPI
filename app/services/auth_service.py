"""Пароли и ограниченные по времени JWT."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from jose import JWTError, jwt
from passlib.hash import bcrypt

from app.config import settings


def hash_password(value: str) -> str:
    """Не допускает молчаливого усечения bcrypt."""
    if len(value.encode()) > 72:
        raise HTTPException(422, "Пароль длиннее 72 байт")
    return str(bcrypt.hash(value))


def verify(value: str, digest: str) -> bool:
    """Сверяет пароль с хешем."""
    return len(value.encode()) <= 72 and bool(bcrypt.verify(value, digest))


def issue(pk: Any, kind: str) -> str:
    """Выпуск токена с отдельным назначением."""
    lifetime = timedelta(minutes=20) if kind == "access" else timedelta(days=7)
    return str(
        jwt.encode(
            {"sub": str(pk), "kind": kind, "exp": datetime.now(UTC) + lifetime},
            settings.secret_key,
            algorithm="HS256",
        )
    )


def subject(token: str, kind: str) -> int:
    """Проверяет подпись, срок и назначение."""
    try:
        data = jwt.decode(
            token,
            settings.secret_key,
            algorithms=["HS256"],
            options={"require_exp": True, "require_sub": True},
        )
        if data.get("kind") == kind:
            return int(data["sub"])
    except (ValueError, JWTError):
        pass
    raise HTTPException(401, "Требуется вход")
