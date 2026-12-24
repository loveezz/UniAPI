from tests.helpers import exercise


def test_product_crud(client):
    """Проверка всех операций для products."""
    exercise(client, "product")
