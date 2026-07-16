from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from .cache import cache_dir
from .rune_page import RunePage


def profile_dir(champion_id: int, position: str, map_id: int) -> Path:
    safe_position = "".join(char for char in position.upper() if char.isalnum() or char in ("_", "-"))
    return cache_dir() / "profiles" / f"champion-{champion_id}" / f"map-{map_id}" / f"position-{safe_position}"


def save_profiles(champion_id: int, position: str, map_id: int, pages: list[RunePage], source: str = "lcu") -> None:
    directory = profile_dir(champion_id, position, map_id)
    if directory.exists():
        shutil.rmtree(directory)
    directory.mkdir(parents=True, exist_ok=True)
    saved_at = int(time.time())
    for index, page in enumerate(pages, start=1):
        payload = {
            "version": 1,
            "source": source,
            "savedAt": saved_at,
            "championId": champion_id,
            "position": position,
            "mapId": map_id,
            "index": index,
            "profile": page.to_cache_payload(),
        }
        (directory / f"{index:02d}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def load_profiles(champion_id: int, position: str, map_id: int, base_name: str) -> list[RunePage]:
    directory = profile_dir(champion_id, position, map_id)
    if not directory.exists():
        return []
    pages: list[RunePage] = []
    for path in sorted(directory.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        page = RunePage.from_cache_payload(payload["profile"])
        pages.append(page)
    return rename_cached_profiles(pages, base_name)


def rename_cached_profiles(pages: list[RunePage], base_name: str) -> list[RunePage]:
    if len(pages) == 1:
        return [RunePage(base_name, pages[0].primary_style_id, pages[0].sub_style_id, pages[0].selected_perk_ids)]
    return [
        RunePage(f"{base_name} #{index}", page.primary_style_id, page.sub_style_id, page.selected_perk_ids)
        for index, page in enumerate(pages, start=1)
    ]
