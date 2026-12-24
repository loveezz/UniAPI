from pydantic import BaseModel

from app.models.types import schema
from generated import entities

_spec = entities["user"]

UserCreate = schema(_spec, "Create")

UserUpdate = schema(_spec, "Update")

UserResponse = schema(_spec, "Response")


class UserList(BaseModel):
    """Страница результатов."""

    items: list[UserResponse]
    total: int
    skip: int
    limit: int
