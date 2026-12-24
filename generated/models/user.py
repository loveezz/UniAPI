"""Таблица users. Простой ключ id исключает частичные зависимости.
Для 3НФ зависимости между неключевыми полями проверяет автор домена.
"""

from app.models.base import Base
from app.models.types import column
from generated import entities

_spec = entities["user"]


class User(Base):
    """Запись users."""

    __tablename__ = "users"
    __table_args__ = ()

    id = column(_spec, "id")

    username = column(_spec, "username")

    email = column(_spec, "email")

    hashed_password = column(_spec, "hashed_password")

    role = column(_spec, "role")

    is_active = column(_spec, "is_active")

    created_at = column(_spec, "created_at")
