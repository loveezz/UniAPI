"""Вывод диаграмм из того же описания, что и ORM."""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from app.utils.validators import Data, normalize

templates = Environment(
    loader=FileSystemLoader("codegen_templates"),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)


def graph(d: Data) -> Data:
    """Включает физические таблицы M:N."""
    tables: dict[str, list[str]] = {}
    edges = []
    by = {e["name"]: e for e in d["entities"]}
    for e in d["entities"]:
        name = e["table_name"]
        tables[name] = []
        for f in e["fields"]:
            flags = ", ".join(
                k
                for k, test in [
                    ("PK", f["primary_key"]),
                    ("FK", f["foreign_key"]),
                    ("UK", f["unique"]),
                ]
                if test
            )
            tables[name].append(
                f"{f['type'].split('(')[0]} {f['name']} {flags}".strip()
            )
            if f["foreign_key"]:
                card = (
                    ("o|" if f["nullable"] else "||")
                    + "--"
                    + ("o|" if f["unique"] else "o{")
                )
                edges.append((f["foreign_key"].split(".")[0], name, f["name"], card))
    for name, pair in d["joins"].items():
        tables[name] = []
        for n in pair:
            e = by[n]
            tables[name].append(f"{e['columns'][e['pk']]['type']} {n}_id PK, FK")
            edges.append((e["table_name"], name, n + "_id", "||--o{"))
    return dict(tables=tables, edges=edges)


def generate_er_diagram(domain_config: Data) -> str:
    """Получить Mermaid из исходного или нормализованного словаря."""
    d = domain_config if "joins" in domain_config else normalize(domain_config)
    return templates.get_template("er_diagram.mmd.j2").render(**graph(d))


def render_image(path: Path, tables: dict[str, list[str]], edges: list[Any]) -> None:
    """Автономный рендер без системного Graphviz."""
    from PIL import Image, ImageDraw, ImageFont

    y = 24
    positions = {}
    width = max(360, 12 * max(len(r) for rows in tables.values() for r in rows) + 44)
    for name, rows in tables.items():
        positions[name] = y
        y += 64 + 24 * len(rows)
    w = width + 240 + len(edges) * 24
    img = Image.new("RGB", (w, y), "#f5f6fc")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=16)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{y}" font-family="monospace" font-size="16">'
    ]

    def label(x: int, y: int, s: str, color: str = "#252a48") -> None:
        draw.text((x, y), s, font=font, fill=color)
        svg.append(f'<text x="{x}" y="{y+14}" fill="{color}">{s}</text>')

    for i, (src, dst, key, card) in enumerate(edges):
        a, b = positions[src] + 16, positions[dst] + 42 + 24 * next(
            j for j, r in enumerate(tables[dst]) if r.split()[1] == key
        )
        x = width + 140 + 24 * i
        points = [(width, a), (x, a), (x, b), (width, b)]
        draw.line(points, fill="#5564af", width=2)
        coords = " ".join(f"{u},{v}" for u, v in points)
        svg.append(f'<polyline points="{coords}" stroke="#5564af" fill="none"/>')
        label(width + 10, b - 19, card)
    for name, rows in tables.items():
        y = positions[name]
        for j, s in enumerate([name, *rows]):
            color = "#494cc2" if not j else "#e8eafa"
            draw.rectangle((24, y, width, y + 24), fill=color)
            svg.append(
                f'<rect x="24" y="{y}" width="{width-24}" height="24" fill="{color}"/>'
            )
            label(34, y + 3, s, "white" if not j else "#252a48")
            y += 24
    if path.suffix == ".png":
        img.save(path)
    else:
        path.write_text("\n".join(svg + ["</svg>"]), encoding="utf8")


def write_docs(d: Data) -> None:
    """Записать ER и блок-схему."""
    options = d["generation"]
    if not options["auth_flowchart"] and not options["er_diagram"]:
        return
    folder = Path(d["er_diagram"]["output_dir"])
    folder.mkdir(parents=True, exist_ok=True)
    if options["auth_flowchart"]:
        (folder / "auth_flowchart.mmd").write_text(
            templates.get_template("auth_flowchart.mmd.j2").render(d=d), encoding="utf8"
        )
    if not options["er_diagram"]:
        return
    g = graph(d)
    for fmt in d["er_diagram"]["format"]:
        path = folder / ("er_diagram." + fmt)
        if fmt == "mermaid":
            path.with_suffix(".mmd").write_text(generate_er_diagram(d), encoding="utf8")
        elif fmt == "dot":
            lines = ["digraph ER {", "node [shape=box];"]
            for name, rows in g["tables"].items():
                lines.append(f'"{name}" [label="' + "\\n".join([name, *rows]) + '"];')
            for src, dst, key, card in g["edges"]:
                lines.append(f'"{src}" -> "{dst}" [label="{key} {card}"];')
            path.write_text("\n".join(lines + ["}"]), encoding="utf8")
        else:
            render_image(path, **g)
