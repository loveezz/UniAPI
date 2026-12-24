"""Командный интерфейс UniAPI."""

import argparse
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

import yaml

from app.utils.backup import create_backup, restore_backup
from app.utils.codegen import generate
from app.utils.er_diagram import write_docs
from app.utils.validators import configure_access, load, normalize


async def ingest(file: str, entity: str) -> None:
    """Импортировать и вывести отчёт после фиксации транзакции."""
    from app.database import async_session
    from app.services.import_service import import_data

    async with async_session.begin() as db:
        report = await import_data(file, entity, db)
    print(json.dumps(asdict(report), ensure_ascii=False, indent=2))


def new_entity(path: Path) -> None:
    """Добавить каркас сущности после проверки."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    name = input("Имя сущности: ")
    raw["entities"].append(
        dict(
            name=name,
            label=input("Название: "),
            table_name=input("Таблица: ") or name + "s",
            display_field="name",
            fields=[
                dict(name="id", type="integer", primary_key=True),
                dict(name="name", type="string(100)"),
            ],
        )
    )
    normalize(raw)
    path.write_text(
        (
            json.dumps(raw, ensure_ascii=False, indent=2)
            if path.suffix == ".json"
            else yaml.safe_dump(raw, allow_unicode=True, sort_keys=False)
        ),
        encoding="utf8",
    )


def main() -> None:
    """Команды выполняются из корня проекта."""
    parser = argparse.ArgumentParser(description="UniAPI Toolkit")
    parser.add_argument("--domain", default="domain.yaml")
    subs = parser.add_subparsers(dest="command", required=True)
    for name in (
        "validate",
        "backup",
        "seed",
        "new-entity",
    ):
        subs.add_parser(name)
    full = subs.add_parser(
        "stealth", help="Собрать отдельное приложение из текущего домена"
    )
    full.add_argument("--name", required=True)
    full.add_argument("--output", type=Path, required=True)
    staged = subs.add_parser(
        "stealth-package", help="Экспортировать результат generate"
    )
    staged.add_argument("output", type=Path)
    staged.add_argument("--name")
    diagrams = subs.add_parser("generate-er")
    for mode in (
        diagrams,
        full,
        staged,
        subs.add_parser("generate"),
        subs.add_parser("migrate"),
        subs.add_parser("init-db"),
    ):
        if mode is not diagrams:
            mode.add_argument(
                "--no-auth",
                action="append_const",
                dest="disabled",
                const="auth",
                help="Открытый доступ без входа и регистрации",
            )
            mode.add_argument(
                "--no-registration",
                "--no-register",
                action="append_const",
                dest="disabled",
                const="registration",
                help="Отключить публичную регистрацию",
            )
            mode.add_argument(
                "--crud",
                action="append",
                metavar="[ENTITY=]OPS",
                help="Операции через запятую, например read или product=read,create",
            )
            mode.add_argument(
                "--read-only",
                action="append_const",
                dest="crud",
                const="read",
                help="Только список и карточка",
            )
        for component, description in {
            "frontend": "Отключить страницы, стили и JavaScript",
            "readme": "Пропустить README.md при экспорте",
            "git": "Пропустить создание репозитория и коммитов при экспорте",
            "er_diagram": "Не создавать ER-диаграммы",
            "auth_flowchart": "Не создавать блок-схему авторизации",
            "tests": "Не создавать тесты приложения",
        }.items():
            if mode is diagrams and component not in ("er_diagram", "auth_flowchart"):
                continue
            flags = ["--no-" + component.replace("_", "-")]
            if component == "er_diagram":
                flags.append("--no-er")
            elif component == "auth_flowchart":
                flags.append("--no-auth-flow")
            mode.add_argument(
                *flags,
                action="append_const",
                dest="disabled",
                const=component,
                help=description,
            )
    imp = subs.add_parser("import-data")
    imp.add_argument("file")
    imp.add_argument("entity")
    rest = subs.add_parser("restore")
    rest.add_argument("file")
    rest.add_argument("--yes", action="store_true")
    run = subs.add_parser("run")
    run.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    cmd = args.command
    disabled = set(getattr(args, "disabled", None) or ())
    if cmd in ("stealth", "stealth-package"):
        from app.utils.standalone import package

        if args.output.exists():
            raise ValueError(f"Путь уже существует: {args.output}")
        current = load(args.domain) if cmd == "stealth" else None
        print(
            package(
                args.name or args.output.name,
                args.output,
                current=current,
                disabled=disabled,
                crud=args.crud,
            )
        )
        return
    if cmd == "new-entity":
        return new_entity(Path(args.domain))
    if cmd == "restore":
        if args.yes or input("Заменить содержимое текущей БД? [yes] ") == "yes":
            restore_backup(args.file)
        return
    if cmd == "run":
        import uvicorn

        uvicorn.run("app.main:app", port=args.port)
        return
    if cmd == "seed":
        from generated.seed import seed

        asyncio.run(seed())
        return
    if cmd == "import-data":
        asyncio.run(ingest(args.file, args.entity))
        return
    d = load(args.domain)
    configure_access(d, disabled, getattr(args, "crud", None))
    b = d["backup"]
    if cmd == "validate":
        print("OK", d["project"]["name"])
    elif cmd == "generate":
        generate(d)
    elif cmd == "generate-er":
        write_docs(d)
    elif cmd == "backup":
        print(create_backup(b["directory"], b["format"]))
    elif cmd in ("migrate", "init-db"):
        from alembic.config import Config

        from alembic import command

        if (
            cmd == "migrate"
            or disabled
            or args.crud
            or not Path("generated/domain.json").exists()
        ):
            generate(d)
        if cmd == "migrate" and b["auto_backup_on_migrate"]:
            from sqlalchemy.engine import make_url

            from app.config import settings

            url = make_url(settings.database_url)
            if url.get_backend_name() != "sqlite" or Path(str(url.database)).is_file():
                print(create_backup(b["directory"], b["format"]))
        command.upgrade(Config("alembic.ini"), "head")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, yaml.YAMLError, FileNotFoundError, KeyError) as exc:
        raise SystemExit(str(exc)) from exc
