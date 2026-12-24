from tests.helpers import exercise


def test_category_crud(client):
    """Проверка всех операций для categories."""
    exercise(client, "category")
