from pydantic import BaseModel

from app.models.types import schema
from generated import entities

_spec = entities["product"]

ProductCreate = schema(_spec, "Create")

ProductUpdate = schema(_spec, "Update")

ProductResponse = schema(_spec, "Response")


class ProductList(BaseModel):
    """Страница результатов."""

    items: list[ProductResponse]
    total: int
    skip: int
    limit: int
