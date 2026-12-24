from pydantic import BaseModel

from app.models.types import schema
from generated import entities

_spec = entities["category"]

CategoryCreate = schema(_spec, "Create")

CategoryUpdate = schema(_spec, "Update")

CategoryResponse = schema(_spec, "Response")


class CategoryList(BaseModel):
    """Страница результатов."""

    items: list[CategoryResponse]
    total: int
    skip: int
    limit: int
