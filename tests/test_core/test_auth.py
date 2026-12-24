import pytest

from app.dependencies import auth
from app.services.samples import sample
from generated import domain, entities


@pytest.mark.skipif(not auth["enabled"], reason="Авторизация отключена")
def test_account(client):
    base = domain["project"]["base_url"]
    path = base + "/auth/"
    if not auth["registration"]:
        assert client.post(path + "refresh").status_code == 200
        client.post(path + "logout")
        assert client.get("/register", follow_redirects=False).status_code == 404
        assert client.post(path + "register", json={}).status_code == 404
        return
    client.post(path + "logout")
    frontend = domain.get("generation", {}).get("frontend", True)
    if frontend:
        assert client.get("/", follow_redirects=False).status_code == 307
        assert client.get("/login").status_code == 200
        assert client.get("/register").status_code == 200
    n = auth["entity"]
    data = sample(n, {}, "member")
    assert (
        client.post(path + "register", json=data | {"role": "admin"}).status_code == 422
    )
    assert client.post(path + "register", json=data).status_code == 201
    login = {k: data[k] for k in ("password", auth["login_field"])}
    assert (
        client.post(path + "login", json=login | {"password": "wrong"}).status_code
        == 401
    )
    assert client.post(path + "login", json=login).json()["access_token"]
    client.cookies.delete("access")
    if frontend:
        assert client.get("/login").url.path == "/"
    assert client.post(path + "refresh").status_code == 200
    if "list" in entities[n]["crud"]:
        assert (
            client.get(base + "/" + entities[n]["table_name"] + "/").status_code == 403
        )
    assert client.get("/").status_code == (200 if frontend else 404)
    refresh = client.cookies["refresh"]
    client.post(path + "logout")
    if "list" in entities[n]["crud"]:
        assert (
            client.get(
                base + "/" + entities[n]["table_name"] + "/",
                headers={"Authorization": "Bearer " + refresh},
            ).status_code
            == 401
        )
