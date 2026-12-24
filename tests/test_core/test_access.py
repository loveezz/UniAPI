"""Проверка состава OpenAPI и доступности страниц при смене настроек."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.utils.validators import configure_access, load


def test_entity_operations():
    d = load("examples/library.json")
    configure_access(d, crud=["none", "books=read", "tag=create,delete"])
    assert [e["crud"] for e in d["entities"]] == [
        [],
        ["list", "detail"],
        ["create", "delete"],
        [],
    ]
    with pytest.raises(ValueError):
        configure_access(d, crud=["book=remove"])


def test_open_catalog(tmp_path: Path):
    for folder in ("app", "codegen_templates", "alembic"):
        shutil.copytree(
            folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__")
        )
    for name in ("cli.py", "alembic.ini", "pyproject.toml"):
        shutil.copy(name, tmp_path / name)
    import yaml

    fields = [
        dict(name="id", type="integer", primary_key=True),
        dict(name="title", type="text"),
    ]
    raw = {
        "crud": [],
        "auth": {"enabled": True, "entity": "account"},
        "entities": [
            dict(name="book", table_name="books", fields=fields, crud=["read"]),
            dict(name="tag", table_name="tags", fields=fields, crud=["list", "create"]),
            dict(
                name="account",
                table_name="accounts",
                is_auth_entity=True,
                fields=[
                    fields[0],
                    dict(name="email", type="text", unique=True),
                    dict(name="hashed_password", type="text", hidden=True),
                ],
            ),
        ],
    }
    (tmp_path / "domain.yaml").write_text(yaml.safe_dump(raw), encoding="utf8")

    def run(*cmd):
        subprocess.run(
            [sys.executable, *cmd],
            cwd=tmp_path,
            check=True,
            env={
                **os.environ,
                "PYTHONPATH": str(tmp_path),
                "DATABASE_URL": "sqlite+aiosqlite:///demo.db",
                "PYTHONUTF8": "1",
            },
        )

    run("cli.py", "generate", "--no-auth")
    run("cli.py", "init-db")
    run("cli.py", "seed")
    run(
        "-c",
        """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as c:
    spec=c.get('/openapi.json').json()
    assert 'securitySchemes' not in spec['components']
    assert set(spec['paths'])=={'/api/books/','/api/books/{item_id}','/api/tags/'}
    assert set(spec['paths']['/api/books/'])=={'get'}
    assert c.get('/api/books/').json()['total']==1
    assert c.get('/api/books/1').status_code==200
    assert c.put('/api/books/1',json={}).status_code==405
    assert c.delete('/api/books/1').status_code==405
    assert c.post('/api/books/',json={}).status_code==405
    assert c.post('/api/tags/',json={'title':'tag'}).status_code==201
    assert c.get('/ui/books/1').status_code==200
    assert 'data-delete' not in c.get('/ui/books/1').text
    assert '/ui/books/new' not in c.get('/ui/books').text
    assert '/ui/tags/new' in c.get('/ui/tags').text
    for url in ('/login','/register','/ui/books/new','/ui/books/1/edit','/ui/tags/1','/ui/accounts','/api/accounts/'):
        assert c.get(url,follow_redirects=False).status_code==404,url
""",
    )
    run("cli.py", "generate", "--no-registration", "--read-only")
    run(
        "-c",
        """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as c:
    assert c.get('/api/books/').status_code==401
    assert c.get('/login').status_code==200
    assert '/register' not in c.get('/login').text
    assert c.get('/register',follow_redirects=False).status_code==404
    assert c.post('/api/auth/register',json={}).status_code==404
    assert '/api/auth/login' in app.openapi()['paths']
    assert set(app.openapi()['paths']['/api/tags/'])=={'get'}
""",
    )
