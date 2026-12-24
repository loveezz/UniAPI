import json
from pathlib import Path
from typing import Any

domain: dict[str, Any] = json.loads(
    Path(__file__).with_name("domain.json").read_text(encoding="utf8")
)
entities: dict[str, Any] = {e["name"]: e for e in domain["entities"]}
