"""Смена домена в изолированной копии через публичный CLI."""

import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def test_other_domain(tmp_path: Path) -> None:
    for folder in ("app", "codegen_templates", "alembic", "examples"):
        shutil.copytree(
            folder, tmp_path / folder, ignore=shutil.ignore_patterns("__pycache__")
        )
    for name in ("cli.py", "alembic.ini", "pyproject.toml"):
        shutil.copy(name, tmp_path / name)
    env = os.environ | {
        "DATABASE_URL": "sqlite+aiosqlite:///demo.db",
        "PYTHONUTF8": "1",
    }

    def run(command: str) -> None:
        subprocess.run(
            [sys.executable, "cli.py", "--domain", "examples/library.json", command],
            env=env,
            cwd=tmp_path,
            check=True,
        )

    run("generate")
    versions = tmp_path / "alembic/versions"
    count = len(list(versions.glob("*.py")))
    run("init-db")
    run("migrate")
    assert len(list(versions.glob("*.py"))) == count
    run("seed")
    with closing(sqlite3.connect(tmp_path / "demo.db")) as db:
        assert db.execute(
            "SELECT COUNT(*) FROM books JOIN authors ON authors.id=books.author_id"
        ).fetchone() == (1,)
        assert (
            len(db.execute("PRAGMA foreign_key_list(book_tag_links)").fetchall()) == 2
        )
        assert db.execute("PRAGMA index_list(profiles)").fetchone()[2] == 1
        db.execute("INSERT INTO book_tag_links SELECT books.id,tags.id FROM books,tags")
    assert (tmp_path / "generated/templates/book/edit.html").is_file()
