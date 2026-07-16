from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any


@dataclass(frozen=True)
class RunePage:
    name: str
    primary_style_id: int
    sub_style_id: int
    selected_perk_ids: list[int]

    def to_lcu_payload(self, *, current: bool = True) -> dict[str, Any]:
        return {
            "name": self.name[:50],
            "primaryStyleId": self.primary_style_id,
            "subStyleId": self.sub_style_id,
            "selectedPerkIds": self.selected_perk_ids,
            "current": current,
        }

    def to_cache_payload(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "primaryStyleId": self.primary_style_id,
            "subStyleId": self.sub_style_id,
            "selectedPerkIds": self.selected_perk_ids,
        }

    @classmethod
    def from_cache_payload(cls, payload: dict[str, Any]) -> "RunePage":
        return cls(
            name=str(payload["name"]),
            primary_style_id=int(payload["primaryStyleId"]),
            sub_style_id=int(payload["subStyleId"]),
            selected_perk_ids=[int(perk) for perk in payload["selectedPerkIds"]],
        )


def normalize_page(raw: dict[str, Any], default_name: str) -> RunePage:
    perks = (
        raw.get("selectedPerkIds")
        or raw.get("perkIds")
        or raw.get("perks")
        or raw.get("runeIds")
        or []
    )
    if isinstance(perks, dict):
        perks = perks.get("selectedPerkIds") or perks.get("perkIds") or []
    perk_ids = []
    for perk in perks:
        if isinstance(perk, dict):
            perk = perk.get("id")
        if isinstance(perk, int | str) and str(perk).isdigit():
            perk_ids.append(int(perk))

    primary = (
        raw.get("primaryStyleId")
        or raw.get("primaryPerkStyleId")
        or raw.get("primaryStyle")
        or raw.get("primaryTreeId")
    )
    secondary = (
        raw.get("subStyleId")
        or raw.get("secondaryStyleId")
        or raw.get("secondaryPerkStyleId")
        or raw.get("secondaryStyle")
        or raw.get("secondaryTreeId")
    )

    if not primary or not secondary or len(perk_ids) < 6:
        keys = ", ".join(sorted(raw.keys()))
        raise ValueError(f"Recommendation response did not contain a complete rune page. Keys: {keys}")

    return RunePage(
        name=str(raw.get("name") or raw.get("title") or default_name),
        primary_style_id=int(primary),
        sub_style_id=int(secondary),
        selected_perk_ids=perk_ids,
    )


def name_pages_by_keystone(champion_name: str, pages: list[RunePage], perk_names: dict[int, str]) -> list[RunePage]:
    named_pages: list[RunePage] = []
    used_names: set[str] = set()
    for page in pages:
        keystone_id = page.selected_perk_ids[0] if page.selected_perk_ids else 0
        keystone = perk_names.get(keystone_id, str(keystone_id))
        base_name = f"{champion_name}-{short_keystone_name(keystone)}"
        name = unique_page_name(base_name, used_names)
        named_pages.append(replace(page, name=name))
    return named_pages


def short_keystone_name(name: str, word_limit: int = 2) -> str:
    words = name.split()
    if not words:
        return name
    return " ".join(words[:word_limit])


def unique_page_name(base_name: str, used_names: set[str]) -> str:
    name = base_name[:50]
    if name not in used_names:
        used_names.add(name)
        return name

    for index in range(2, 100):
        suffix = f" #{index}"
        name = f"{base_name[:50 - len(suffix)]}{suffix}"
        if name not in used_names:
            used_names.add(name)
            return name
    return name
