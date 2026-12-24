"""Каждый тест работает на отдельной SQLite."""

import asyncio
import os
import tempfile
from pathlib import Path

import pytest

workspace = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = (
    "sqlite+aiosqlite:///" + (Path(workspace.name) / "test.db").as_posix()
)
os.environ["COOKIE_SECURE"] = "false"


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.database import async_session, engine
    from app.dependencies import auth
    from app.main import app
    from app.models.base import Base
    from app.models.types import schema
    from app.services.crud import values
    from app.services.samples import sample
    from generated import entities
    from generated.models import models

    async def setup():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        if auth["enabled"]:
            n = auth["entity"]
            e = entities[n]
            data = sample(n, {}, "root")
            if "role" in e["columns"]:
                data["role"] = next(
                    k for k, v in auth["permissions"].items() if "*" in v
                )
            async with async_session.begin() as db:
                db.add(
                    models[n](
                        **await values(e, schema(e, "Create").model_validate(data))
                    )
                )
            return {k: data[k] for k in (auth["login_field"], "password")}

    login = asyncio.run(setup())
    with TestClient(app) as c:
        if login:
            from generated import domain

            assert (
                c.post(
                    domain["project"]["base_url"] + "/auth/login", json=login
                ).status_code
                == 200
            )
        yield c
