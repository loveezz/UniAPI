from typing import Any

from generated.models.category import Category as Model1
from generated.models.product import Product as Model2
from generated.models.user import User as Model3

models: dict[str, Any] = {
    "category": Model1,
    "product": Model2,
    "user": Model3,
}
