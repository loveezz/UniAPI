"""Экспорт самодостаточного приложения из снимка домена."""

import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.utils.er_diagram import write_docs
from app.utils.validators import Data

env = Environment(
    loader=FileSystemLoader("codegen_templates/standalone"), undefined=StrictUndefined
)
env.filters["py"] = repr

TYPES = {
    "integer": ("int", "sa.Integer"),
    "bigint": ("int", 'sa.BigInteger().with_variant(sa.Integer(),"sqlite")'),
    "float": ("float", "sa.Float"),
    "datetime": ("datetime", "sa.DateTime"),
    "date": ("date", "sa.Date"),
    "boolean": ("bool", "sa.Boolean"),
    "text": ("str", "sa.Text"),
    "json": ("dict | list", "sa.JSON"),
}


def describe(e: Data, f: Data) -> Data:
    """Преобразовать описание поля в аннотацию и аргументы конструктора."""
    t = f["type"]
    nums = list(map(int, re.findall(r"\d+", t)))
    limits = []
    if t.startswith("string"):
        py, sql = "str", f"sa.String({nums[0]})"
        limits.append(f"max_length={nums[0]}")
    elif t.startswith("decimal"):
        py, sql = "Decimal", f"sa.Numeric({nums[0]}, {nums[1]})"
        limits.extend([f"max_digits={nums[0]}", f"decimal_places={nums[1]}"])
    elif t == "enum":
        vals = ", ".join(map(repr, f["enum_values"]))
        py, sql = (
            "str",
            f"sa.Enum({vals},name='{e['name']}_{f['name']}',native_enum=False,create_constraint=True)",
        )
    else:
        py, sql = TYPES[t]
    args = [sql]
    if f["foreign_key"]:
        args.append(f"sa.ForeignKey({f['foreign_key']!r})")
    if f["primary_key"]:
        args.extend(["primary_key=True", "autoincrement=True"])
    else:
        args.append(f"nullable={f['nullable']}")
    if f["unique"]:
        args.append("unique=True")
    if f["default"] is not None:
        value = repr(f["default"])
        if t in ("date", "datetime") and f["default"] == "now":
            args.append(
                "server_default=sa.func.now()"
                if t == "datetime"
                else "server_default=sa.func.current_date()"
            )
        elif t in ("date", "datetime"):
            args.append(f"default={t}.fromisoformat({value})")
        elif t.startswith("decimal"):
            args.append(f"default=Decimal({str(f['default'])!r})")
        elif t == "json":
            args.append(f"default=lambda: {value}")
        else:
            args.append(f"default={value}")
    optional = " | None" if f["nullable"] else ""
    annotation = py + optional
    validation = (
        "Literal[" + ", ".join(map(repr, f["enum_values"])) + "]" if t == "enum" else py
    ) + optional
    return dict(
        f,
        annotation=annotation,
        validation=validation,
        arguments=", ".join(args),
        limits=limits,
    )


def fields(e: Data, mode: str) -> list[str]:
    """Сохранить разницу между отсутствующим значением и явным null."""
    lines = []
    for f in e["fields"]:
        k = f["name"]
        if (
            f["hidden"]
            or (mode != "Response" and f["primary_key"])
            or (mode == "Register" and k in ("role", "is_active"))
        ):
            continue
        args = [f"title={f['label']!r}", *f["limits"]]
        if mode != "Response" and (
            mode == "Update"
            or f["nullable"]
            or f["default"] is not None
            or (mode == "Create" and e["owner_field"] == k)
        ):
            args.append("default=None")
        lines.append(f"{k}: {f['validation']} = Field({', '.join(args)})")
    if e["is_auth_entity"] and mode != "Response":
        default = "default=None," if mode == "Update" else ""
        lines.append(f"password:str=Field({default}min_length=8,max_length=72)")
    return lines


def source(path: str) -> str:
    """Подключить общие службы к локальным модулям приложения."""
    return (
        Path(path)
        .read_text(encoding="utf8")
        .replace("from generated.models import", "from app.models import")
        .replace("from generated import", "from app.catalog import")
        .replace("generated.schemas.", "app.schemas.")
        .replace("uniapi.db", "app.db")
    )


def put(root: Path, file: str, body: str = "") -> None:
    """Записать файл в выделенной папке сборки."""
    path = root / file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body.rstrip() + "\n", encoding="utf8")


def render(root: Path, d: Data, slug: str, files: dict[str, str]) -> None:
    """Создать модули, которые можно изменять независимо от конструктора."""
    by = {e["name"]: e for e in d["entities"]}

    def template(file: str, name: str, **kwargs: Any) -> None:
        put(
            root,
            file,
            env.get_template(name + ".j2").render(d=d, by=by, slug=slug, **kwargs),
        )

    if d["generation"]["readme"]:
        template("README.md", "README.md")
    template("app/models/__init__.py", "models.py")
    catalog = {}
    schema_imports = []
    routers = []
    includes = []
    for n, e in by.items():
        table = e["table_name"]
        c = e["class_name"]
        if n in ("base", "auth", "import") or table in (
            "auth",
            "pages",
            "components",
            "errors",
            "index",
        ):
            raise ValueError(f"Конфликт имён модулей приложения: {n} / {table}")
        types = {r["target"] for r in e["links"].values()}
        spec = dict(e, fields=[describe(e, f) for f in e["fields"]])
        for rel in e["links"].values():
            owner, _, field = rel["fk"].partition(".")
            rel["optional"] = owner != c or e["columns"][field]["nullable"]
        template(
            f"app/models/{n}.py",
            "model.py",
            e=spec,
            targets=[t for t in by.values() if t["class_name"] in types and t != e],
            checks=[f for f in e["fields"] if f["check"]],
        )
        modes = ["Create", "Update", "Response"]
        if e["is_auth_entity"] and d["auth"]["registration"]:
            modes.append("Register")
        if e["owner_field"]:
            modes.append("Import")
        template(
            f"app/schemas/{n}.py",
            "schema.py",
            e=e,
            schemas={m: fields(spec, m) for m in modes},
        )
        schema_imports.append(f"from .{n} import {c}Create, {c}Response")
        if e["crud"]:
            template(f"app/services/{n}_service.py", "service.py", e=e)
            template(f"app/routers/{table}.py", "router.py", e=e, c=c)
            routers.append(f"from app.routers import {table} as {n}_routes")
            includes.append(f"app.include_router({n}_routes.router,prefix=prefix)")
        for action in (e["pages"] if d["generation"]["frontend"] else ()):
            put(
                root,
                f"app/templates/{table}/{action}.html",
                files[f"generated/templates/{n}/{action}.html"],
            )
        catalog[n] = {
            k: v
            for k, v in e.items()
            if k not in ("columns", "links", "relationships", "fields", "seed")
        }
        catalog[n]["fields"] = [
            {
                k: v
                for k, v in f.items()
                if k not in ("check", "autoincrement", "unique")
            }
            for f in e["fields"]
        ]
        catalog[n]["seed"] = [
            {
                k: v
                for k, v in row.items()
                if k != "password" and not e["columns"].get(k, {}).get("hidden")
            }
            for row in e["seed"]
        ]
    create = {n: e["class_name"] + "Create" for n, e in by.items()}
    response = {n: e["class_name"] + "Response" for n, e in by.items()}

    def registry(mapping: dict[str, str]) -> str:
        return "{" + ",".join(f"{k!r}:{v}" for k, v in mapping.items()) + "}"

    put(
        root,
        "app/schemas/__init__.py",
        "\n".join(schema_imports)
        + f"\ncreate_schemas={registry(create)}\nresponses={registry(response)}",
    )
    settings = {k: d[k] for k in ("project", "auth", "import")}
    if not d["auth"]["enabled"]:
        settings["auth"] = {"enabled": False, "registration": False}
    settings["generation"] = {"frontend": d["generation"]["frontend"]}
    put(
        root,
        "app/catalog.py",
        f'''"""Подписи, настройки таблиц и права доступа."""
from typing import Any
domain:dict[str,Any]={settings!r}
entities:dict[str,Any]={catalog!r}
for item in entities.values():
    item["columns"]={{field["name"]:field for field in item["fields"]}}
''',
    )
    main = source("app/main.py")
    if d["auth"]["enabled"]:
        routers.append("from app.routers import auth as login_api")
        includes.insert(0, "app.include_router(login_api.router,prefix=prefix)")
    if d["generation"]["frontend"]:
        routers.append("from app.routers.pages import install_pages")
        includes.append("install_pages(app)")
    main = (
        main[: main.index("project =")]
        + "\n".join(routers)
        + "\n"
        + main[main.index("project =") : main.index('if domain["auth"]')]
        + "\n".join(includes)
        + "\n"
        + main[
            main.index("@app.exception_handler(IntegrityError)") : main.index(
                "if domain.get("
            )
        ]
    )
    put(root, "app/main.py", main)


def frontend(root: Path, files: dict[str, str], auth: Data) -> None:
    """Добавить страницы и ресурсы, необходимые для браузера."""
    pages = (
        source("app/routers/pages.py")
        .replace('["app/templates", "generated/templates"]', '"app/templates"')
        .replace("{e['name']}/{action}", "{table}/{action}")
        .replace('"home.html"', '"index.html"')
    )
    if not auth["enabled"]:
        pages = (
            pages[: pages.index("async def account(")]
            + pages[pages.index('@router.get("/")') :]
        )
    put(root, "app/routers/pages.py", pages)
    javascript = source("app/static/js/main.js")
    if not auth["enabled"]:
        javascript = (
            javascript[: javascript.index("  if (response.status === 401")]
            + javascript[javascript.index("  if (!response.ok)") :]
        )
        javascript = javascript.split("document.querySelector('#logout')")[0]
    put(root, "app/static/js/main.js", javascript)
    for path in Path("app/templates").rglob("*.html"):
        if path.parent.name == "auth" and (
            not auth["enabled"]
            or (path.stem == "register" and not auth["registration"])
        ):
            continue
        content = (
            source(str(path))
            .replace("UniAPI / ", "")
            .replace(">U</span>", ">{{ d.project.name[0]|upper }}</span>")
            .replace('<link rel="stylesheet" href="/theme/theme.css">', "")
        )
        put(root, path.as_posix().replace("/home.html", "/index.html"), content)
    put(
        root,
        "app/static/css/style.css",
        files["generated/static/theme.css"] + "\n" + source("app/static/css/style.css"),
    )


def runtime(root: Path, d: Data, files: dict[str, str]) -> None:
    """Собрать только используемые модули и шаблоны."""
    enabled = d["auth"]["enabled"]
    for folder in ("app", "app/routers", "app/services", "app/utils"):
        put(root, folder + "/__init__.py")
    for filename in [
        "app/config.py",
        "app/database.py",
        "app/models/base.py",
        "app/utils/backup.py",
        "alembic/env.py",
        "alembic/script.py.mako",
    ]:
        put(root, filename, source(filename))
    deps = source("app/dependencies.py")
    crud = source("app/services/crud.py").split("def build_router(")[0]
    crud = (
        crud.replace(
            "Общие операции для сгенерированных маршрутов.", "Поиск и доступ к записям."
        )
        .replace(
            "from app.utils.validators import Data",
            "from app.schemas import responses",
        )
        .replace("from app.models.types import field_type", "")
        .replace("e: Data", "e: dict[str,Any]")
        .replace("-> Data:", "-> dict[str,Any]:")
        .replace("data: Data", "data: dict[str,Any]")
        .replace(
            '_, typ, _ = field_type(e, e["columns"][k])',
            'typ = responses[e["name"]].model_fields[k].annotation',
        )
    )
    if enabled:
        n = d["auth"]["entity"]
        e = next(item for item in d["entities"] if item["name"] == n)
        c = e["class_name"]
        code = source("app/routers/auth.py").replace(
            "from app.models.types import schema",
            f"from app.schemas.{n} import {c}Register as Register",
        )
        code = code.replace('Register: Any = schema(e, "Register", True)', "")
        if not d["auth"]["registration"]:
            code = (
                code[: code.index('if auth["registration"]')]
                + code[code.index('@router.post("/login")') :]
            )
        put(root, "app/routers/auth.py", code)
        put(
            root, "app/services/auth_service.py", source("app/services/auth_service.py")
        )
    else:
        deps = '''from typing import Any
from app.catalog import domain
auth=domain["auth"]
async def get_current_user()->None:
    """Открытый доступ."""
    return None

def permissions(user:Any)->list[str]:
    return ["*"]

def allowed(user:Any,e:dict[str,Any],action:str,row:Any=None)->bool:
    return action in e["crud"]
'''
        crud = crud.replace(
            "from app.services.auth_service import hash_password", ""
        ).replace(", identity, permissions", ", permissions")
        crud = (
            crud[: crud.index('    if e["is_auth_entity"]')]
            + crud[crud.index("    return data") :]
        )
        crud = (
            crud[: crud.index('    if not {"read"')]
            + crud[crud.index("    if q and") :]
        )
    put(root, "app/dependencies.py", deps)
    put(root, "app/services/crud.py", crud)
    if d["generation"]["frontend"]:
        frontend(root, files, d["auth"])
    imp = source("app/services/import_service.py").replace(
        "from app.models.types import schema", ""
    )
    imp = imp.replace(
        'create = schema(e, "Import")',
        'create = getattr(import_module("app.schemas."+entity_name),e["class_name"]+"Import")',
    )
    put(root, "app/services/import_service.py", imp)
    samples = source("app/services/samples.py")
    put(
        root,
        "app/services/samples.py",
        samples + """
if __name__=="__main__":
    import asyncio
    asyncio.run(seed_entities(list(entities)))
""",
    )
    if d["generation"]["tests"]:
        export_tests(root, d, files)
    put(
        root,
        "alembic.ini",
        "[alembic]\nscript_location = %(here)s/alembic\nprepend_sys_path = .\npath_separator = os",
    )
    (root / "alembic/versions").mkdir()
    put(root, "backups/.gitkeep")
    put(root, "data/.gitkeep")
    for e in d["entities"]:
        if e["account_table"]:
            continue
        for ext in d["import"]["supported_formats"]:
            path = Path(f"data/{e['table_name']}.{ext}")
            if path.is_file() and not path.is_symlink():
                (root / path).write_bytes(path.read_bytes())
    write_docs(
        dict(
            d,
            er_diagram={
                "output_dir": str(root / "docs"),
                "format": list(set(d["er_diagram"]["format"]) | {"mermaid"}),
            },
        )
    )


def export_tests(root: Path, d: Data, files: dict[str, str]) -> None:
    """Собрать тесты приложения и общие фикстуры."""
    put(root, "tests/__init__.py")
    put(root, "tests/helpers.py", source("tests/helpers.py"))
    fixture = (
        source("tests/conftest.py")
        .replace(
            "from app.models.types import schema",
            "from app.schemas import create_schemas",
        )
        .replace('schema(e, "Create")', "create_schemas[n]")
    )
    put(root, "tests/conftest.py", fixture)
    put(
        root,
        "tests/test_api.py",
        "from tests.helpers import exercise\n"
        + "\n".join(
            files[f"tests/test_generated/test_{e['name']}.py"].replace(
                "from tests.helpers import exercise", ""
            )
            for e in d["entities"]
        ),
    )
    if d["auth"]["enabled"]:
        put(root, "tests/test_auth.py", source("tests/test_core/test_auth.py"))
    put(
        root,
        "tests/test_models.py",
        """from sqlalchemy.orm import configure_mappers
from app.models import models

def test_keys():
    configure_mappers()
    for model in models.values():
        assert len(model.__table__.primary_key)==1
        for key in model.__table__.foreign_keys:
            assert key.column.primary_key
""",
    )
    put(
        root,
        "tests/test_import.py",
        (
            """import asyncio
from app.database import async_session
from app.services.import_service import import_data
from app.catalog import entities

def test_missing_columns(client,tmp_path):
    async def check():
        path=tmp_path/"invalid.json"
        path.write_text('[{"__unknown__":1}]')
        async with async_session.begin() as db:
            report=await import_data(str(path),next(iter(entities)),db)
            assert report.failed==report.total==1
    asyncio.run(check())
"""
            if "json" in d["import"]["supported_formats"]
            else """from app.services.import_service import ImportResult
def test_empty_report():
    assert ImportResult().total==0
"""
        ),
    )
    put(root, "tests/test_backup.py", source("tests/test_core/test_backup.py"))


def metadata(root: Path, d: Data, slug: str) -> None:
    """Изолировать настройки, секреты и зависимости приложения."""
    excludes = {
        "pyyaml",
        "pillow",
        "black",
        "ruff",
        "mypy",
        "types-PyYAML",
        "pytest",
        "pytest-asyncio",
        "httpx<0.29",
    }
    if not d["generation"]["frontend"]:
        excludes.add("jinja2")
    if not d["auth"]["enabled"]:
        excludes.update(
            {"python-jose[cryptography]>=3.4", "passlib[bcrypt]", "bcrypt==4.0.1"}
        )
    if "csv" not in d["import"]["supported_formats"]:
        excludes.add("pandas")
    if "xlsx" not in d["import"]["supported_formats"]:
        excludes.add("openpyxl")
    put(
        root,
        "requirements.txt",
        "\n".join(
            line
            for line in source("requirements.txt").splitlines()
            if line not in excludes
        ),
    )
    dev = ["-r requirements.txt", "black", "ruff"]
    if d["generation"]["tests"]:
        dev.extend(["pytest", "httpx<0.29"])
    put(root, "requirements-dev.txt", "\n".join(dev))
    put(
        root,
        ".gitignore",
        ".env\n.venv/\n*.db*\n*.log\n__pycache__/\n*.py[cod]\n.*cache/\nbackups/*\n!backups/.gitkeep",
    )
    example = (
        "DATABASE_URL=sqlite+aiosqlite:///app.db\nDEBUG=false\nCOOKIE_SECURE=false\n"
    )
    put(root, ".env.example", example + "# SECRET_KEY=")
    put(root, ".env", example + "SECRET_KEY=" + secrets.token_urlsafe(48))
    style = source("pyproject.toml").split("[tool.black]", 1)[1].split("[tool.mypy]")[0]
    config = f"""[project]
name="{slug}"
version="1.0.0"
requires-python=">=3.11"
dynamic=["dependencies"]
[tool.setuptools.dynamic]
dependencies={{file=["requirements.txt"]}}
[tool.setuptools.packages.find]
include=["app*"]
[tool.black]""" + style
    if d["generation"]["tests"]:
        config += '[tool.pytest.ini_options]\npythonpath=["."]\ntestpaths=["tests"]'
    put(root, "pyproject.toml", config)


def finalize(root: Path, tmp: Path) -> None:
    """Собрать ревизию с нуля на временной SQLite и проверить её."""
    environ = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(root),
        "PYTHONUTF8": "1",
        "DATABASE_URL": "sqlite+aiosqlite:///" + (tmp / "check.db").as_posix(),
        "RUFF_CACHE_DIR": str(tmp / "ruff"),
    }

    def run(*args: str) -> None:
        subprocess.run([sys.executable, "-m", *args], cwd=root, env=environ, check=True)

    run("alembic", "revision", "--autogenerate", "--rev-id", "001", "-m", "initial")
    migration = root / "alembic/versions/001_initial.py"
    lines = migration.read_text(encoding="utf8").splitlines()
    migration.write_text(
        "\n".join(line for line in lines if not line.strip().startswith("# ###")),
        encoding="utf8",
    )
    run("black", "-q", ".")
    run("ruff", "check", "--fix", "--quiet", ".")
    run("black", "-q", ".")
    run("ruff", "check", ".")
    run("black", "--check", "-q", ".")
    run("alembic", "upgrade", "head")
    run("alembic", "check")
    run("alembic", "downgrade", "base")
    run("alembic", "upgrade", "head")
    subprocess.run(
        [sys.executable, "-c", "from app.main import app; app.openapi()"],
        cwd=root,
        env=environ,
        check=True,
    )


def repository(root: Path) -> None:
    """Разделить текущую сборку на коммиты по подсистемам."""

    git_env = {
        key: value
        for key, value in os.environ.items()
        if key
        not in {
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
            "GIT_COMMON_DIR",
            "GIT_OBJECT_DIRECTORY",
        }
    }

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=root, env=git_env, check=True)

    git("init", "-q", "--template=")
    git("config", "core.autocrlf", "false")
    groups = [
        (
            "Initial commit: project setup",
            [
                ".gitignore",
                ".env.example",
                "requirements.txt",
                "requirements-dev.txt",
                "pyproject.toml",
                "app/__init__.py",
                "app/database.py",
                "app/config.py",
            ],
        ),
        (
            "Add database models and initial migration",
            ["app/models", "app/schemas", "alembic", "alembic.ini"],
        ),
        (
            "Add API routes and access control",
            [
                "app/catalog.py",
                "app/dependencies.py",
                "app/main.py",
                "app/routers",
                "app/services",
            ],
        ),
        ("Add HTML templates and styling", ["app/templates", "app/static"]),
        (
            "Add import service and backup utilities",
            ["app/utils", "app/services/import_service.py", "backups", "data"],
        ),
        (
            (
                "Add tests and documentation"
                if (root / "tests").is_dir()
                else "Add documentation"
            ),
            ["tests", "docs", "README.md"],
        ),
    ]
    for message, paths in groups:
        paths = [path for path in paths if (root / path).exists()]
        if not paths:
            continue
        if "app/services" in paths:
            paths.append(":(exclude)app/services/import_service.py")
        git("add", "--", *paths)
        git("commit", "-qm", message)


def package(
    name: str,
    destination: Path,
    git: bool = True,
    current: Data | None = None,
    *,
    disabled: set[str] | None = None,
    crud: list[str] | None = None,
) -> Path:
    """Публикация только после проверок, без перезаписи чужих файлов."""
    output = destination.resolve()
    slug = re.sub("[^a-z0-9]+", "-", name.lower()).strip("-") or "application"
    if not name.strip() or any(ch in name for ch in "\r\n\x00"):
        raise ValueError("Укажите название проекта")
    if output.exists():
        raise ValueError(f"Путь уже существует: {output}")
    from app.utils.codegen import build_sources
    from app.utils.validators import Generation, configure_access

    if current is None:
        snapshot = Path("generated/domain.json")
        if not snapshot.is_file():
            raise ValueError("Сначала выполните generate")
        current_snapshot = json.loads(snapshot.read_text(encoding="utf8"))
    else:
        current_snapshot = current
    options = Generation.model_validate(
        current_snapshot.get("generation", {})
    ).model_dump()
    d = {**current_snapshot, "generation": options}
    configure_access(d, disabled, crud)
    if current is None:
        paths = []
        if options["tests"]:
            paths = [f"tests/test_generated/test_{e['name']}.py" for e in d["entities"]]
        if options["frontend"]:
            paths.append("generated/static/theme.css")
            paths.extend(
                f"generated/templates/{e['name']}/{action}.html"
                for e in d["entities"]
                for action in e["pages"]
            )
        files = {path: source(path) for path in paths if Path(path).exists()}
        if len(files) != len(paths):
            defaults = build_sources(d)
            for path in set(paths) - files.keys():
                files[path] = defaults[path]
    else:
        files = build_sources(d)
        d = json.loads(files["generated/domain.json"])
    d["project"]["name"] = name
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        tmp = Path(folder)
        root = tmp / "project"
        render(root, d, slug, files)
        runtime(root, d, files)
        metadata(root, d, slug)
        finalize(root, tmp)
        if git and options["git"]:
            repository(root)
        root.rename(output)
    return output
