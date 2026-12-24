"""Экспорт в новую папку не должен менять основной проект."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.utils.standalone import package


def test_protect_existing(tmp_path: Path) -> None:
    file = tmp_path / "work.py"
    file.write_text("answer=42")
    with pytest.raises(ValueError, match="Путь уже существует"):
        package("test", tmp_path, git=False)
    assert file.read_text() == "answer=42"


def test_library_export(tmp_path: Path) -> None:
    out = tmp_path / "books"
    snapshot = Path("generated/domain.json")
    before = snapshot.read_bytes()
    subprocess.run(
        [
            sys.executable,
            "cli.py",
            "--domain",
            "examples/library.json",
            "stealth",
            "--name",
            "Library",
            "--output",
            str(out),
            "--no-git",
        ],
        check=True,
    )
    assert snapshot.read_bytes() == before
    assert (out / "alembic/versions/001_initial.py").is_file()
    assert (out / "app/templates/books/list.html").is_file()
    assert "mapped_column" in (out / "app/models/book.py").read_text(encoding="utf8")
    assert "python-jose" not in (out / "requirements.txt").read_text()
    assert not any(
        (out / name).exists()
        for name in (
            ".git",
            "generated",
            "domain.yaml",
            "codegen_templates",
            "cli.py",
            "app/routers/auth.py",
        )
    )
    assert not list(out.rglob("*.pyc"))
    env = {
        **os.environ,
        "PYTHONPATH": str(out),
        "DATABASE_URL": "sqlite+aiosqlite:///books.db",
    }
    for command in (["alembic", "upgrade", "head"], ["app.services.samples"]):
        subprocess.run([sys.executable, "-m", *command], check=True, cwd=out, env=env)
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    assert client.get('/v1/books/').json()['total']==1
    assert client.get('/ui/books').status_code==200
    assert client.get('/ui/books/1/edit').status_code==200
""",
        ],
        cwd=out,
        env=env,
        check=True,
    )


def test_backend_snapshot(tmp_path: Path) -> None:
    """Флаги и настройки YAML действуют на снимок и последующий экспорт."""
    import shutil

    import yaml

    for name in ("app", "alembic", "codegen_templates", "tests"):
        shutil.copytree(
            name,
            tmp_path / name,
            ignore=shutil.ignore_patterns("__pycache__", "test_generated"),
        )
    for name in ("cli.py", "alembic.ini", "requirements.txt", "pyproject.toml"):
        shutil.copy(name, tmp_path / name)
    import json

    d = json.loads(Path("examples/library.json").read_text(encoding="utf8"))
    d["generation"] = {"git": False, "tests": False}
    (tmp_path / "domain.yaml").write_text(yaml.safe_dump(d), encoding="utf8")
    env = os.environ | {
        "PYTHONPATH": str(tmp_path),
        "DATABASE_URL": "sqlite+aiosqlite:///demo.db",
        "PYTHONUTF8": "1",
    }

    def run(*args: str, folder: Path = tmp_path) -> None:
        subprocess.run(
            [sys.executable, *args],
            cwd=folder,
            env=env | {"PYTHONPATH": str(folder)},
            check=True,
        )

    run("cli.py", "generate", "--no-frontend", "--no-readme", "--no-er")
    assert not (tmp_path / "tests/test_generated").exists()
    assert not list((tmp_path / "docs").glob("er_diagram.*"))
    assert not (tmp_path / "generated/templates").exists()
    assert not (tmp_path / "generated/static").exists()
    assert not (tmp_path / "docs/auth_flowchart.mmd").exists()
    run("cli.py", "stealth-package", "api", "--no-auth-flowchart")
    output = tmp_path / "api"
    for name in (
        ".git",
        "README.md",
        "app/templates",
        "app/static",
        "app/routers/pages.py",
    ):
        assert not (output / name).exists()
    assert "jinja2" not in (output / "requirements.txt").read_text()
    assert not (output / "tests").exists()
    assert not list((output / "docs").glob("er_diagram.*"))
    assert not (output / "docs").exists()
    dev = (output / "requirements-dev.txt").read_text()
    assert "pytest" not in dev and "httpx" not in dev
    assert "pytest" not in (output / "pyproject.toml").read_text()
    for folder in (tmp_path, output):
        run("-m", "alembic", "upgrade", "head", folder=folder)
        run(
            "-c",
            """
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    assert client.get('/v1/books/').status_code==200
    assert client.get('/docs').status_code==200
    assert client.get('/openapi.json').status_code==200
    for path in ('/','/ui/books','/static/js/main.js','/theme/theme.css'):
        response=client.get(path)
        assert response.status_code==404 and response.headers["content-type"]=="application/json"
""",
            folder=folder,
        )
