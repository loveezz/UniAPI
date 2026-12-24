from tests.helpers import exercise


def test_user_crud(client):
    """Проверка всех операций для users."""
    exercise(client, "user")
