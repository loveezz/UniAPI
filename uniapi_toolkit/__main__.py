"""Создание каталога проекта и запуск команд в нём."""

import argparse
import subprocess
import sys
import tempfile
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from zipfile import ZipFile


def init(destination: Path) -> None:
    """Распаковать комплект в новый каталог, сохранив существующие проекты."""
    target = destination.absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Путь уже существует: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    archive = files("uniapi_toolkit").joinpath("project.zip")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        project = Path(tmp) / "project"
        with archive.open("rb") as stream, ZipFile(stream) as package:
            package.extractall(project)
        (project / "backups").mkdir(exist_ok=True)
        project.rename(target)
    print(f"Проект создан в {target}")


def main() -> None:
    """Команда uniapi и python -m uniapi_toolkit."""
    parser = argparse.ArgumentParser(
        prog="uniapi",
        description="UniAPI Toolkit · создайте проект через uniapi init PATH, затем выполните uniapi validate в его каталоге.",
    )
    parser.add_argument(
        "--version", action="version", version=version("uniapi-framework")
    )
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("init", help="Создать новый проект").add_argument(
        "path", type=Path
    )
    args = sys.argv[1:]
    if args and args[0] == "init":
        try:
            init(parser.parse_args().path)
        except OSError as exc:
            parser.error(str(exc))
        return
    if args == ["--version"]:
        parser.parse_args()
    if Path("cli.py").is_file() and Path("codegen_templates").is_dir():
        raise SystemExit(
            subprocess.call([sys.executable, "cli.py", *(args or ["--help"])])
        )
    if args and args[0] not in ("-h", "--help"):
        parser.error("Войдите в каталог проекта или выполните uniapi init PATH")
    parser.print_help()


if __name__ == "__main__":
    main()
