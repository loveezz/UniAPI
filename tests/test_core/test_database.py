import pytest

from generated import domain, entities


def test_docs(client):
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/missing").status_code == 404
    assert client.get("/docs").status_code == 200
    assert client.get("/").status_code == (
        200 if domain.get("generation", {}).get("frontend", True) else 404
    )


@pytest.mark.skipif(
    domain["project"]["name"] != "Магазин"
    or "product" not in entities
    or "create" not in entities["category"]["crud"]
    or not {"create", "list"} <= set(entities["product"]["crud"]),
    reason="Пример магазина",
)
def test_catalog(client):
    prefix = domain["project"]["base_url"]
    key = client.post(prefix + "/categories/", json={"name": "Test"}).json()["id"]
    path = prefix + "/products/"
    for price, status in [(-1, 409), (100, 201), (200, 201)]:
        assert (
            client.post(
                path, json=dict(name="Tea", category_id=key, price=price)
            ).status_code
            == status
        )
    response = client.get(path + "?status=active&q=Tea&sort=-price&limit=1").json()
    assert response["total"] == 2
    assert response["items"][0]["price"] == "200.00"
    assert client.get(path + "?sort=missing").status_code == 422
    assert client.get(path + "?status=archived").json()["total"] == 0
