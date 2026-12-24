"""Генерация исходников и ревизий."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import black

from app.utils.er_diagram import templates, write_docs
from app.utils.validators import Data


def build_sources(d: Data) -> dict[str, str]:
    """Подготовить шаблоны и модули без записи в рабочий проект."""
    by = {e["name"]: e for e in d["entities"]}
    files = {
        "generated/domain.json": json.dumps(
            d, ensure_ascii=False, indent=2, default=str
        ),
        "generated/__init__.py": """import json
from pathlib import Path
from typing import Any
domain:dict[str,Any]=json.loads(Path(__file__).with_name("domain.json").read_text(encoding="utf8"))
entities:dict[str,Any]={e["name"]:e for e in domain["entities"]}
""",
    }

    def render(path: str, template: str, **kwargs: Any) -> None:
        files[path] = templates.get_template(template + ".j2").render(
            d=d, by=by, **kwargs
        )

    render("generated/models/__init__.py", "registry.py")
    frontend = d["generation"]["frontend"]
    if frontend:
        render("generated/static/theme.css", "style.css")
    render("generated/seed.py", "seed.py")
    for n, e in by.items():
        for part in ["model", "schema", "router"]:
            render(f"generated/{part}s/{n}.py", part + ".py", e=e)
        for action in (e["pages"] if frontend else ()):
            template = "form" if action in ("create", "edit") else action
            render(
                f"generated/templates/{n}/{action}.html",
                f"page_{template}.html",
                e=e,
                action=action,
            )
        if d["generation"]["tests"]:
            render(f"tests/test_generated/test_{n}.py", "test.py", e=e)
    if d["generation"]["tests"]:
        files["tests/test_generated/__init__.py"] = ""
    for folder in ("generated/routers", "generated/schemas"):
        files[folder + "/__init__.py"] = ""
    return files


def generate(d: Data) -> None:
    """Обновить файлы, удаляя только предыдущие результаты по манифесту."""
    files = build_sources(d)
    manifest = Path("generated/manifest.json")
    old = json.loads(manifest.read_text()) if manifest.exists() else []
    for name, value in files.items():
        if name.endswith(".py"):
            files[name] = black.format_str(
                value, mode=black.Mode(target_versions={black.TargetVersion.PY311})
            )
    for name, value in files.items():
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf8")
    for name in set(old) - files.keys():
        path = Path(name).resolve()
        if any(
            path.is_relative_to(Path(p).resolve())
            for p in ("generated", "tests/test_generated")
        ):
            path.unlink(missing_ok=True)
    manifest.write_text(json.dumps(list(files), indent=2))
    subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--fix",
            "--quiet",
            "generated",
            *(["tests/test_generated"] if d["generation"]["tests"] else []),
        ],
        check=True,
    )
    write_docs(d)
    subprocess.run([sys.executable, "-m", "app.utils.codegen"], check=True)


def revision() -> None:
    """Сравнение с последней ревизией независимо от состояния рабочей БД."""
    from alembic.config import Config

    from alembic import command

    cfg = Config("alembic.ini")
    with tempfile.TemporaryDirectory() as tmp:
        cfg.attributes["url"] = (
            "sqlite+aiosqlite:///" + (Path(tmp) / "history.db").as_posix()
        )
        command.upgrade(cfg, "head")

        def skip_empty(ctx: Any, rev: Any, directives: list[Any]) -> None:
            if directives[0].upgrade_ops.is_empty():
                directives.clear()

        versions = Path("alembic/versions")
        previous = set(versions.glob("*.py"))
        results = command.revision(
            cfg,
            message="domain",
            autogenerate=True,
            process_revision_directives=skip_empty,
        )
        if results:
            created = [str(path) for path in set(versions.glob("*.py")) - previous]
            if not created:
                raise RuntimeError("Не найден файл новой миграции")
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "ruff",
                    "check",
                    "--fix",
                    "--quiet",
                    *created,
                ],
                check=True,
            )
            subprocess.run([sys.executable, "-m", "black", "-q", *created], check=True)
            command.upgrade(cfg, "head")


if __name__ == "__main__":
    revision()
