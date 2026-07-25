from __future__ import annotations

import json
import time
from pathlib import Path

from .cache import cache_dir


def spell_dir(champion_id: int, position: str, map_id: int) -> Path:
    safe_position = "".join(char for char in position.upper() if char.isalnum() or char in ("_", "-"))
    return cache_dir() / "spells" / f"champion-{champion_id}" / f"map-{map_id}" / f"position-{safe_position}"


def save_spell_ids(champion_id: int, position: str, map_id: int, spell1_id: int, spell2_id: int, source: str = "opgg") -> None:
    directory = spell_dir(champion_id, position, map_id)
    directory.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "source": source,
        "savedAt": int(time.time()),
        "championId": champion_id,
        "position": position,
        "mapId": map_id,
        "spell1Id": spell1_id,
        "spell2Id": spell2_id,
    }
    (directory / "spells.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_spell_ids(champion_id: int, position: str, map_id: int) -> tuple[int, int] | None:
    path = spell_dir(champion_id, position, map_id) / "spells.json"
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return int(payload["spell1Id"]), int(payload["spell2Id"])
