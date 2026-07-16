from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def cache_dir() -> Path:
    candidates = []
    if os.environ.get("LOLRUNES_CACHE_DIR"):
        candidates.append(Path(os.environ["LOLRUNES_CACHE_DIR"]))
    candidates.append(Path.home() / ".lolrunes")
    candidates.append(Path.cwd() / ".lolrunes-cache")

    for base in candidates:
        try:
            base.mkdir(parents=True, exist_ok=True)
            return base
        except PermissionError:
            continue
    raise PermissionError("Cannot create cache directory. Set LOLRUNES_CACHE_DIR to a writable path.")


def load_json(name: str) -> Any | None:
    path = cache_dir() / name
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(name: str, value: Any) -> None:
    path = cache_dir() / name
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
