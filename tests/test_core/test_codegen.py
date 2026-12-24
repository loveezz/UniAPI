import pytest

from app.utils.er_diagram import generate_er_diagram, write_docs
from app.utils.validators import load, normalize


def test_library():
    d = load("examples/library.json")
    assert "book_tag_links" in d["joins"]
    assert d["entities"][3]["columns"]["author_id"]["unique"]
    assert "authors ||--o{ books" in generate_er_diagram(d)
    assert "book_tag_links" in generate_er_diagram(d)


def test_invalid():
    with pytest.raises(ValueError):
        normalize({"entities": [{"name": "bad", "table_name": "bad", "fields": []}]})


def test_optional_auth_flowchart(tmp_path):
    d = load("examples/library.json")
    d["er_diagram"]["output_dir"] = str(tmp_path)
    d["generation"]["auth_flowchart"] = False
    write_docs(d)
    assert (tmp_path / "er_diagram.mmd").is_file()
    assert not (tmp_path / "auth_flowchart.mmd").exists()
