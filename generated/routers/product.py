from app.services.crud import build_router
from generated import entities
from generated.schemas.product import (
    ProductCreate,
    ProductList,
    ProductResponse,
    ProductUpdate,
)

router = build_router(
    entities["product"], ProductCreate, ProductUpdate, ProductResponse, ProductList
)
