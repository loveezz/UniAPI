"""Таблица products. Простой ключ id исключает частичные зависимости.
Для 3НФ зависимости между неключевыми полями проверяет автор домена.
category_id → categories.id хранит ссылку без дублирования атрибутов.
"""

from sqlalchemy import CheckConstraint
from sqlalchemy.orm import relationship

from app.models.base import Base
from app.models.types import column
from generated import entities

_spec = entities["product"]


class Product(Base):
    """Запись products."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(_spec["columns"]["price"]["check"], name="ck_product_price"),
    )

    id = column(_spec, "id")

    name = column(_spec, "name")

    price = column(_spec, "price")

    status = column(_spec, "status")

    category_id = column(_spec, "category_id")

    created_at = column(_spec, "created_at")

    category = relationship(
        "Category",
        back_populates="products",
        uselist=False,
        foreign_keys="Product.category_id",
    )
