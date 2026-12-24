from app.services.crud import build_router
from generated import entities
from generated.schemas.user import UserCreate, UserList, UserResponse, UserUpdate

router = build_router(entities["user"], UserCreate, UserUpdate, UserResponse, UserList)
