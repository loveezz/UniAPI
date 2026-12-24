"""Единое представление типов ORM и схем запросов."""

import re
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, create_model

from app.utils.validators import Data

TYPES: dict[str, tuple[Any, Any]] = {
    "integer": (sa.Integer, int),
    "bigint": (sa.BigInteger().with_variant(sa.Integer(), "sqlite"), int),
    "text": (sa.Text, str),
    "boolean": (sa.Boolean, bool),
    "datetime": (sa.DateTime, datetime),
    "date": (sa.Date, date),
    "float": (sa.Float, float),
    "json": (sa.JSON, dict | list),
}


def field_type(e: Data, f: Data) -> tuple[Any, Any, Data]:
    """Возвращает SQL-тип, Python-тип и ограничения Pydantic."""
    t = f["type"]
    args = list(map(int, re.findall(r"\d+", t)))
    if t.startswith("string"):
        return sa.String(args[0]), str, {"max_length": args[0]}
    if t.startswith("decimal"):
        return (
            sa.Numeric(args[0], args[1]),
            Decimal,
            {"max_digits": args[0], "decimal_places": args[1]},
        )
    if t == "enum":
        name = e["name"] + "_" + f["name"]
        values = f["enum_values"]
        return (
            sa.Enum(*values, name=name, native_enum=False, create_constraint=True),
            Enum(name, {f"value_{i}": v for i, v in enumerate(values)}, type=str),
            {},
        )
    sql, py = TYPES[t]
    return sql, py, {}


def column(e: Data, key: str) -> Any:
    """Создаёт столбец с ограничениями на уровне БД."""
    f = e["columns"][key]
    sql, typ, _ = field_type(e, f)
    args: list[Any] = []
    if f["foreign_key"]:
        args.append(sa.ForeignKey(f["foreign_key"]))

    default = f["default"]
    if default == "now" and f["type"] in ("datetime", "date"):
        default = datetime.now if f["type"] == "datetime" else date.today
    elif default is not None and f["type"] != "enum":
        default = TypeAdapter(typ).validate_python(default)
    return sa.Column(
        sql,
        *args,
        primary_key=f["primary_key"],
        nullable=f["nullable"],
        unique=f["unique"],
        default=default,
        autoincrement=f["autoincrement"],
    )


def schema(e: Data, mode: str, register: bool = False) -> type[BaseModel]:
    """Различает пропуск и явный null при частичном обновлении."""
    fields: Data = {}
    response = mode == "Response"
    for f in e["fields"]:
        k = f["name"]
        if (
            f["hidden"]
            or (not response and f["primary_key"])
            or (register and k in ("role", "is_active"))
        ):
            continue
        _, typ, limits = field_type(e, f)
        default: Any = ...
        if f["nullable"]:
            typ = typ | None
        if not response and (
            mode == "Update"
            or f["nullable"]
            or f["default"] is not None
            or (mode == "Create" and k == e["owner_field"])
        ):
            default = None
        fields[k] = (typ, Field(default=default, title=f["label"], **limits))
    if e["is_auth_entity"] and not response:
        fields["password"] = (
            str,
            Field(
                default=None if mode == "Update" else ..., min_length=8, max_length=72
            ),
        )
    return create_model(
        e["class_name"] + mode,
        __config__=ConfigDict(
            extra="forbid",
            from_attributes=True,
            use_enum_values=True,
            allow_inf_nan=False,
        ),
        **fields,
    )
