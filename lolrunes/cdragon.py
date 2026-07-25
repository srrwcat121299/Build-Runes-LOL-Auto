from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

from .cache import load_json, save_json
from .http import HttpClient

BASE = "https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/default/v1"
CACHE_TTL_SECONDS = 60 * 60 * 24


@dataclass(frozen=True)
class StaticData:
    champions: list[dict[str, Any]]
    perks: list[dict[str, Any]]
    styles: list[dict[str, Any]]
    spells: list[dict[str, Any]] = field(default_factory=list)

    @property
    def champion_by_slug(self) -> dict[str, dict[str, Any]]:
        return {slug(champ["name"]): champ for champ in self.champions if champ.get("id", -1) >= 0}

    @property
    def champion_names(self) -> dict[int, str]:
        return {int(champ["id"]): champ["name"] for champ in self.champions if champ.get("id", -1) >= 0}

    @property
    def champion_icons(self) -> dict[int, str]:
        return {
            int(champ["id"]): champ["squarePortraitPath"]
            for champ in self.champions
            if champ.get("id", -1) >= 0 and champ.get("squarePortraitPath")
        }

    @property
    def champion_aliases(self) -> dict[int, str]:
        return {
            int(champ["id"]): champ["alias"]
            for champ in self.champions
            if champ.get("id", -1) >= 0 and champ.get("alias")
        }

    @property
    def perk_names(self) -> dict[int, str]:
        return {int(perk["id"]): perk["name"] for perk in self.perks}

    @property
    def style_names(self) -> dict[int, str]:
        return {int(style["id"]): style["name"] for style in self.styles}

    def spell_id(self, name: str, game_mode: str) -> int | None:
        needle = name.strip().lower()
        for spell in self.spells:
            if str(spell.get("name", "")).strip().lower() != needle:
                continue
            if game_mode in (spell.get("gameModes") or []):
                return int(spell["id"])
        return None


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def load_static_data(force_refresh: bool = False) -> StaticData:
    cached = load_json("cdragon-static.json")
    now = int(time.time())
    if cached and not force_refresh and now - int(cached.get("saved_at", 0)) < CACHE_TTL_SECONDS and "spells" in cached:
        return StaticData(cached["champions"], cached["perks"], cached["styles"], cached["spells"])

    http = HttpClient()
    champions_resp = http.request("GET", f"{BASE}/champion-summary.json")
    perks_resp = http.request("GET", f"{BASE}/perks.json")
    styles_resp = http.request("GET", f"{BASE}/perkstyles.json")
    spells_resp = http.request("GET", f"{BASE}/summoner-spells.json")
    responses = (
        ("champions", champions_resp),
        ("perks", perks_resp),
        ("styles", styles_resp),
        ("spells", spells_resp),
    )
    for label, resp in responses:
        if resp.status >= 400:
            raise RuntimeError(f"CommunityDragon {label} request failed with HTTP {resp.status}: {resp.body}")

    champions = champions_resp.body
    perks = perks_resp.body
    style_payload = styles_resp.body
    spells = spells_resp.body
    champions = champions.get("champions", champions) if isinstance(champions, dict) else champions
    styles = style_payload.get("styles", style_payload) if isinstance(style_payload, dict) else style_payload
    spells = spells.get("spells", spells) if isinstance(spells, dict) else spells
    payload = {"saved_at": now, "champions": champions, "perks": perks, "styles": styles, "spells": spells}
    save_json("cdragon-static.json", payload)
    return StaticData(champions, perks, styles, spells)


def champion_id(data: StaticData, query: str) -> int:
    match = data.champion_by_slug.get(slug(query))
    if not match:
        choices = ", ".join(sorted(champ["name"] for champ in data.champions if champ.get("id", -1) >= 0)[:20])
        raise ValueError(f"Unknown champion '{query}'. Try one of: {choices} ...")
    return int(match["id"])
