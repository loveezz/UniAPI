from app.services.crud import build_router
from generated import entities
from generated.schemas.category import (
    CategoryCreate,
    CategoryList,
    CategoryResponse,
    CategoryUpdate,
)

router = build_router(
    entities["category"], CategoryCreate, CategoryUpdate, CategoryResponse, CategoryList
)
