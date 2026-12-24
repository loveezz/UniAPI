import sqlite3
from contextlib import closing

from sqlalchemy.engine import make_url

from app.config import settings
from app.utils.backup import create_backup, restore_backup


def test_restore(tmp_path, monkeypatch):
    file = tmp_path / "source.db"
    monkeypatch.setattr(
        settings, "database_url", "sqlite+aiosqlite:///" + file.as_posix()
    )
    with closing(sqlite3.connect(make_url(settings.database_url).database)) as db:
        db.executescript("create table t(x text); insert into t values ('Тест');")
    backup = create_backup(str(tmp_path))
    for ext in [".sql", ".db"]:
        with closing(sqlite3.connect(file)) as db:
            db.executescript("delete from t;")
        restore_backup(str(backup.with_suffix(ext)))
        with closing(sqlite3.connect(file)) as db:
            assert db.execute("select * from t").fetchall() == [("Тест",)]
