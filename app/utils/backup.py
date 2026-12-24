"""Копирование и восстановление SQLite и PostgreSQL."""

import os
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.config import settings


def postgres(program: str, *args: str) -> None:
    """Параметры подключения libpq без пароля в аргументах процесса."""
    url = make_url(settings.database_url)
    env = os.environ.copy()
    for key, v in dict(
        PGUSER=url.username,
        PGPASSWORD=url.password,
        PGHOST=url.host,
        PGPORT=url.port,
        PGDATABASE=url.database,
    ).items():
        if v is not None:
            env[key] = str(v)
    subprocess.run([program, *args], env=env, check=True)


def create_backup(backup_dir: str = "backups", fmt: str = "sql") -> Path:
    """Снимок SQLite и его SQL либо результат pg_dump."""
    path = Path(backup_dir) / datetime.now().strftime("backup_%Y%m%d_%H%M%S_%f")
    path.parent.mkdir(parents=True, exist_ok=True)
    url = make_url(settings.database_url)
    out = path.with_suffix("." + fmt)
    if url.get_backend_name() == "sqlite":
        db = Path(str(url.database)).resolve(strict=True)
        with (
            closing(sqlite3.connect(db)) as src,
            closing(sqlite3.connect(path.with_suffix(".db"))) as dest,
        ):
            src.backup(dest)
            path.with_suffix(".sql").write_text(
                "\n".join(dest.iterdump()), encoding="utf8"
            )
        if fmt == "dump":
            return path.with_suffix(".db")
    else:
        postgres(
            "pg_dump",
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "-Fc" if fmt == "dump" else "-Fp",
            "-f",
            str(out),
        )
    return out


def restore_backup(backup_file: str) -> None:
    """Проверяет снимок SQLite перед записью. SQL должен быть доверенным."""
    path = Path(backup_file).resolve(strict=True)
    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite":
        with closing(sqlite3.connect(":memory:")) as src:
            if path.suffix == ".sql":
                src.executescript(path.read_text(encoding="utf8"))
            elif path.suffix == ".db":
                with closing(sqlite3.connect(path)) as db:
                    db.backup(src)
            else:
                raise ValueError("Нужен .db или .sql")
            if (
                src.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                or src.execute("PRAGMA foreign_key_check").fetchone()
                or not src.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table'"
                ).fetchone()
            ):
                raise ValueError("Некорректный снимок")
            with closing(sqlite3.connect(str(url.database))) as dest:
                src.backup(dest)
    elif path.suffix == ".dump":
        postgres(
            "pg_restore",
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "-1",
            "-d",
            str(url.database),
            str(path),
        )
    elif path.suffix == ".sql":
        postgres("psql", "-X", "-v", "ON_ERROR_STOP=1", "-1", "-f", str(path))
    else:
        raise ValueError("Нужен .dump или .sql")
