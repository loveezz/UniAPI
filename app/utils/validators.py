"""Проверка и нормализация доверенной конфигурации."""

import keyword
import re
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def identifier(s: str) -> str:
    """Имя должно подходить Python, SQL и путям."""
    if (
        not re.fullmatch("[a-z][a-z0-9_]{0,55}", s)
        or keyword.iskeyword(s)
        or s in ("metadata", "registry", "mro")
    ):
        raise ValueError(f"Недопустимое имя {s}")
    return s


Name = Annotated[str, AfterValidator(identifier)]
Data = dict[str, Any]


class Strict(BaseModel):
    """Опечатки в описании схемы недопустимы."""

    model_config = ConfigDict(extra="forbid")


class Column(Strict):
    name: Name
    type: str = Field(
        pattern=r"^(integer|bigint|string\([1-9]\d*\)|text|boolean|datetime|date|float|decimal\([1-9]\d*,\s*\d+\)|enum|json)$"
    )
    primary_key: bool = False
    autoincrement: bool = False
    nullable: bool = False
    unique: bool = False
    default: Any = None
    label: str = ""
    hidden: bool = False
    foreign_key: str = ""
    check: str = ""
    enum_values: list[str] = []


class Relation(Strict):
    name: Name | None = None
    target: Name
    type: Literal["one_to_many", "many_to_one", "one_to_one", "many_to_many"]
    back_populates: Name | None = None
    foreign_key: Name | None = None


class UI(Strict):
    list_display: list[str] = []
    list_filters: list[str] = []
    search_fields: list[str] = []
    sort_fields: list[str] = []
    detail_fields: list[str] = []


Operation = Literal["read", "list", "detail", "create", "update", "delete"]
ALL_OPERATIONS: list[Operation] = ["read", "create", "update", "delete"]


class Entity(Strict):
    crud: list[Operation] | None = None
    name: Name
    table_name: Name
    label: str = ""
    label_plural: str = ""
    display_field: str = ""
    fields: list[Column]
    relationships: list[Relation] = []
    is_auth_entity: bool = False
    owner_field: str = ""
    ui: UI = UI()
    seed: list[Data] = []


class Auth(Strict):
    registration: bool = True
    enabled: bool = False
    entity: str = ""
    login_field: str = "email"
    password_field: str = "hashed_password"
    roles: list[str] = ["admin", "user"]
    permissions: dict[str, list[str]] = {"admin": ["*"], "user": ["read"]}


class Project(Strict):
    name: str = "UniAPI"
    description: str = ""
    base_url: str = Field(default="/api", pattern=r"^(/[a-zA-Z0-9_-]+)+$")


class Theme(Strict):
    primary_color: str = "#4F46E5"
    secondary_color: str = "#65708a"
    font_family: str = "Segoe UI, sans-serif"
    font_size_base: str = "16px"
    border_radius: str = "8px"


class ImportOptions(Strict):
    supported_formats: list[Literal["csv", "json", "xlsx"]] = ["csv", "json", "xlsx"]
    batch_size: int = Field(default=1000, gt=0)
    error_report: bool = True


class Backup(Strict):
    directory: str = "backups"
    format: Literal["sql", "dump"] = "sql"
    auto_backup_on_migrate: bool = False


class Diagram(Strict):
    format: list[Literal["mermaid", "png", "svg", "dot"]] = ["mermaid"]
    output_dir: str = "docs"


class Generation(Strict):
    frontend: bool = True
    readme: bool = True
    git: bool = True
    er_diagram: bool = True
    auth_flowchart: bool = True
    tests: bool = True


class Domain(Strict):
    crud: list[Operation] = ALL_OPERATIONS
    generation: Generation = Generation()
    project: Project = Project()
    theme: Theme = Theme()
    entities: list[Entity] = Field(min_length=1)
    auth: Auth = Auth()
    imports: ImportOptions = Field(default_factory=ImportOptions, alias="import")
    backup: Backup = Backup()
    er_diagram: Diagram = Diagram()


def require(ok: Any, msg: str) -> None:
    """Ошибка с привязкой к конфигурации."""
    if not ok:
        raise ValueError(msg)


def configure_access(
    d: Data, disabled: set[str] | None = None, crud: list[str] | None = None
) -> None:
    """Свести настройки домена и CLI к перечню разрешённых операций."""
    from typing import get_args

    auth = d["auth"]
    disabled = disabled or set()
    for key in disabled.intersection(d["generation"]):
        d["generation"][key] = False
    if "auth" in disabled:
        auth["enabled"] = False
    auth["registration"] = (
        auth["enabled"]
        and auth.get("registration", True)
        and "registration" not in disabled
    )
    if not auth["enabled"]:
        d["generation"]["auth_flowchart"] = False

    by = {e["name"]: e for e in d["entities"]}
    table_names = {e["table_name"]: e["name"] for e in d["entities"]}
    overrides: dict[str, list[str]] = {}
    for rule in crud or []:
        target, _, raw_ops = rule.rpartition("=")
        if target and target not in by:
            target = table_names.get(target, target)
        require(not target or target in by, f"Нет сущности {target}")
        require(target not in overrides, f"Повтор настройки CRUD: {target or 'общая'}")
        values = [x.strip() for x in raw_ops.split(",")]
        if values == ["none"]:
            values = []
        require(
            set(values) <= set(get_args(Operation)),
            f"Неизвестная операция CRUD: {raw_ops}",
        )
        overrides[target] = values
    for name, e in by.items():
        e.setdefault("account_table", e["is_auth_entity"] or auth["entity"] == name)
        e["is_auth_entity"] = auth["enabled"] and e["account_table"]
        choices = e.get("crud")
        if choices is None:
            choices = d.get("crud", ALL_OPERATIONS)
        ops = set(overrides.get(name, overrides.get("", choices)))
        if "read" in ops:
            ops.update(("list", "detail"))
        if not auth["enabled"]:
            e["owner_field"] = ""
            if e["account_table"]:
                ops.clear()
        e["crud"] = [
            key
            for key in ("list", "detail", "create", "update", "delete")
            if key in ops
        ]
        e["pages"] = [key for key in ("list", "detail", "create") if key in ops]
        if {"update", "detail"} <= ops:
            e["pages"].append("edit")


def normalize(raw: Data) -> Data:
    """Сводит парные объявления к одной связи и двум ORM-атрибутам."""
    d = Domain.model_validate(raw).model_dump(by_alias=True)
    entities = d["entities"]
    by = {e["name"]: e for e in entities}
    tables = {e["table_name"]: e for e in entities}
    require(len(by) == len(tables) == len(entities), "Повтор имени или таблицы")
    auth = d["auth"]
    marked = [e["name"] for e in entities if e["is_auth_entity"]]
    auth["entity"] = auth["entity"] or (marked[0] if marked else "")
    if auth["enabled"]:
        require(
            set(auth["permissions"]) <= set(auth["roles"]),
            "Неизвестная роль в permissions",
        )
        require(
            auth["entity"] in by and (not marked or marked == [auth["entity"]]),
            "Неоднозначная auth.entity",
        )
    for e in entities:
        n = e["name"]
        e["class_name"] = "".join(s.capitalize() for s in n.split("_"))
        e["label"] = e["label"] or n
        e["label_plural"] = e["label_plural"] or e["table_name"]
        e["account_table"] = n in marked or auth["entity"] == n
        e["is_auth_entity"] = auth["enabled"] and auth["entity"] == n
        e["columns"] = {f["name"]: f for f in e["fields"]}
        pk = [f for f in e["fields"] if f["primary_key"]]
        require(
            len(pk) == 1
            and pk[0]["type"] in ("integer", "bigint")
            and not pk[0]["hidden"]
            and not pk[0]["nullable"],
            f"{n}: нужен один открытый целочисленный ПК",
        )
        e["pk"] = pk[0]["name"]
        pk[0]["autoincrement"] = True
        require(len(e["columns"]) == len(e["fields"]), f"{n}: повтор поля")
        e["links"] = {}
    require(
        len({e["class_name"] for e in entities}) == len(by), "Совпадают имена классов"
    )
    d["joins"] = {}
    for e in entities:
        for r in e["relationships"]:
            require(r["target"] in by, f"Нет цели {r['target']}")
            t = by[r["target"]]
            kind = r["type"]
            many = kind == "many_to_many"
            left = r["name"] or (
                t["table_name"] if many or kind == "one_to_many" else t["name"]
            )
            right = r["back_populates"] or (
                e["table_name"] if many or kind == "many_to_one" else e["name"]
            )
            if many:
                require(e is not t, "Самоссылка M:N требует отдельной сущности")
                secondary = "_".join(sorted([e["name"], t["name"]])) + "_links"
                require(secondary not in tables, "Конфликт таблицы связи")
                d["joins"][secondary] = sorted([e["name"], t["name"]])
                fk = ""
            else:
                secondary = ""
                child, parent = (t, e) if kind == "one_to_many" else (e, t)

                def candidates(c: Data, p: Data) -> list[str]:
                    return [
                        f["name"]
                        for f in c["fields"]
                        if f["foreign_key"] == p["table_name"] + "." + p["pk"]
                    ]

                if kind == "one_to_one" and candidates(t, e) and not candidates(e, t):
                    child, parent = t, e
                existing = candidates(child, parent)
                key = r["foreign_key"] or (
                    existing[0] if len(existing) == 1 else parent["name"] + "_id"
                )
                ref = parent["table_name"] + "." + parent["pk"]
                if key not in child["columns"]:
                    col = Column(
                        name=key, type=parent["columns"][parent["pk"]]["type"]
                    ).model_dump()
                    child["columns"][key] = col
                    child["fields"].append(col)
                col = child["columns"][key]
                require(col["foreign_key"] in ("", ref), f"Конфликт FK {key}")
                col["foreign_key"] = ref
                if kind == "one_to_one":
                    col["unique"] = True
                fk = child["class_name"] + "." + key
            for src, dst, a, b, plural in [
                (e, t, left, right, kind == "one_to_many"),
                (t, e, right, left, kind == "many_to_one"),
            ]:
                link = dict(
                    target=dst["class_name"],
                    back=b,
                    many=many or plural,
                    secondary=secondary,
                    fk=fk,
                )
                require(
                    a not in src["columns"] and src["links"].get(a, link) == link,
                    f"Конфликт связи {a}",
                )
                src["links"][a] = link
    for e in entities:
        cols = e["columns"]
        if e["is_auth_entity"]:
            pwd = auth["password_field"]
            login = auth["login_field"]
            require(
                pwd in cols
                and cols.get(login, {}).get("unique")
                and not cols[login]["hidden"]
                and not cols[login]["nullable"]
                and (
                    cols[pwd]["type"] == "text"
                    or (
                        cols[pwd]["type"].startswith("string")
                        and int(cols[pwd]["type"][7:-1]) >= 60
                    )
                )
                and login != pwd
                and "password" not in cols,
                "Проверьте поля авторизации",
            )
            cols[pwd]["hidden"] = True
            if "is_active" in cols:
                require(
                    cols["is_active"]["type"] == "boolean"
                    and isinstance(cols["is_active"]["default"], bool),
                    "Проверьте is_active",
                )
            if "role" in cols:
                require(
                    cols["role"]["type"] == "enum"
                    and set(cols["role"]["enum_values"]) == set(auth["roles"])
                    and cols["role"]["default"] in auth["roles"]
                    and "*" not in auth["permissions"].get(cols["role"]["default"], []),
                    "Проверьте роли",
                )
        if auth["enabled"] and (e["owner_field"] or "owner_id" in cols):
            e["owner_field"] = e["owner_field"] or "owner_id"
            account = by[auth["entity"]]
            require(
                cols.get(e["owner_field"], {}).get("foreign_key")
                == account["table_name"] + "." + account["pk"],
                "Поле владельца должно ссылаться на аккаунт",
            )
        for f in e["fields"]:
            f["label"] = f["label"] or f["name"]
            typ = f["type"]
            if typ == "enum":
                vals = f["enum_values"]
                require(
                    vals
                    and len(set(vals)) == len(vals)
                    and (f["default"] is None or f["default"] in vals),
                    "Проверьте enum_values",
                )
            if typ.startswith("decimal"):
                p, s = map(int, re.findall(r"\d+", typ))
                require(p >= s, "Масштаб больше точности")
            if f["foreign_key"]:
                table, key = f["foreign_key"].split(".")
                require(
                    table in tables
                    and tables[table]["pk"] == key
                    and tables[table]["columns"][key]["type"] == typ,
                    f"Ошибка FK {table}.{key}",
                )
        require(
            not set(e["ui"]["list_filters"]).intersection(
                {"skip", "limit", "sort", "q"}
            ),
            "Зарезервированный параметр фильтра",
        )
        visible = [k for k, v in cols.items() if not v["hidden"]]
        e["display_field"] = e["display_field"] or visible[0]
        require(e["display_field"] in visible, "Ошибка display_field")
        for key, fields in e["ui"].items():
            require(set(fields) <= set(visible), f"Ошибка ui.{key}")
            if not fields and key in ("list_display", "detail_fields", "sort_fields"):
                e["ui"][key] = visible
    configure_access(d)
    return d


def load(path: str = "domain.yaml") -> Data:
    """YAML также допускает JSON."""
    return normalize(yaml.safe_load(Path(path).read_text(encoding="utf-8-sig")))
