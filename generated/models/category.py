"""Таблица categories. Простой ключ id исключает частичные зависимости.
Для 3НФ зависимости между неключевыми полями проверяет автор домена.
"""

from sqlalchemy.orm import relationship

from app.models.base import Base
from app.models.types import column
from generated import entities

_spec = entities["category"]


class Category(Base):
    """Запись categories."""

    __tablename__ = "categories"
    __table_args__ = ()

    id = column(_spec, "id")

    name = column(_spec, "name")

    description = column(_spec, "description")

    created_at = column(_spec, "created_at")

    products = relationship(
        "Product",
        back_populates="category",
        uselist=True,
        foreign_keys="Product.category_id",
    )
