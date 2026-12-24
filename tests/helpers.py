"""Проверка выбранных операций без зависимости от публичного POST."""

import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import async_session
from app.services.samples import sample, seed_entities
from generated import domain, entities
from generated.models import models


def exercise(client: TestClient, name: str) -> None:
    """Сверить опубликованные маршруты и проверить доступные операции."""
    e = entities[name]
    ops = e["crud"]
    path = domain["project"]["base_url"] + "/" + e["table_name"] + "/"
    api = client.get("/openapi.json").json()["paths"]
    for op, method, suffix in [
        ("list", "get", ""),
        ("detail", "get", "{item_id}"),
        ("create", "post", ""),
        ("update", "put", "{item_id}"),
        ("delete", "delete", "{item_id}"),
    ]:
        assert (method in api.get(path + suffix, {})) == (op in ops)
    if not ops:
        assert client.get(path).status_code == 404
        return

    async def prepare():
        await seed_entities([n for n in entities if n != name or "create" not in ops])
        refs = {}
        async with async_session() as db:
            for n, spec in entities.items():
                pk = await db.scalar(select(getattr(models[n], spec["pk"])).limit(1))
                if pk is not None:
                    refs[spec["table_name"]] = pk
        return refs

    refs = asyncio.run(prepare())
    if "create" in ops:
        response = client.post(path, json=sample(name, refs, "case"))
        assert response.status_code == 201, response.text
        assert all(f["name"] not in response.json() for f in e["fields"] if f["hidden"])
        key = str(response.json()[e["pk"]])
    else:
        assert client.post(path, json={}).status_code in (404, 405)
        key = str(refs.get(e["table_name"], 1))
    if "list" in ops:
        assert client.get(path + "?limit=1").status_code == 200
    if "create" not in ops and e["table_name"] not in refs:
        return
    if "detail" in ops:
        assert client.get(path + key).status_code == 200
    response = client.put(path + key, json={})
    assert response.status_code in ((200,) if "update" in ops else (404, 405))
    if domain["generation"]["frontend"]:
        for page, suffix in [
            ("list", ""),
            ("create", "/new"),
            ("detail", "/" + key),
            ("edit", "/" + key + "/edit"),
        ]:
            status = client.get("/ui/" + e["table_name"] + suffix).status_code
            assert status == (200 if page in e["pages"] else 404)
    response = client.delete(path + key)
    assert response.status_code in ((204,) if "delete" in ops else (404, 405))
    if "delete" in ops and "detail" in ops:
        assert client.get(path + key).status_code == 404
