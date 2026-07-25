from __future__ import annotations

import re
import urllib.error
from http.client import RemoteDisconnected

from .cdragon import StaticData, slug
from .http import HttpClient
from .spell_cache import load_spell_ids, save_spell_ids

OPGG_BASE = "https://op.gg/lol"

# LCU position -> op.gg URL position segment. Positions without an entry (e.g. NONE)
# fall back to op.gg's default build page for the champion's most-played role.
POSITION_SEGMENTS = {
    "TOP": "top",
    "JUNGLE": "jungle",
    "MIDDLE": "mid",
    "BOTTOM": "adc",
    "UTILITY": "support",
}

# LCU map id -> (op.gg URL section, CommunityDragon summoner-spell gameModes filter).
MAP_SECTIONS = {
    11: ("champions", "CLASSIC"),
    12: ("modes/aram", "ARAM"),
    30: ("modes/arena", "CHERRY"),
}

SPELL_TABLE_RE = re.compile(r"SummonerSpells Table.*?<tbody>\s*<tr>(.*?)</tr>", re.DOTALL)
ALT_TEXT_RE = re.compile(r'alt="([^"]+)"')


def game_mode_for_map(map_id: int) -> str | None:
    entry = MAP_SECTIONS.get(map_id)
    return entry[1] if entry else None


def build_url(champion_slug: str, map_id: int, position: str) -> str | None:
    entry = MAP_SECTIONS.get(map_id)
    if not entry:
        return None
    section, _ = entry
    if section != "champions":
        return f"{OPGG_BASE}/{section}/{champion_slug}/build"
    segment = POSITION_SEGMENTS.get(position.upper())
    path = f"champions/{champion_slug}/build" + (f"/{segment}" if segment else "")
    return f"{OPGG_BASE}/{path}"


def parse_top_spell_names(html: str) -> tuple[str, str] | None:
    match = SPELL_TABLE_RE.search(html)
    if not match:
        return None
    names = ALT_TEXT_RE.findall(match.group(1))
    if len(names) < 2:
        return None
    return names[0], names[1]


def fetch_top_spell_names(champion_slug: str, map_id: int, position: str, http: HttpClient | None = None) -> tuple[str, str] | None:
    url = build_url(champion_slug, map_id, position)
    if not url:
        return None
    client = http or HttpClient()
    resp = client.request("GET", url)
    if resp.status >= 400 or not isinstance(resp.body, str):
        return None
    return parse_top_spell_names(resp.body)


def build_page_url(data: StaticData, champion_id: int, map_id: int, position: str) -> str | None:
    alias = data.champion_aliases.get(champion_id)
    if not alias:
        return None
    return build_url(slug(alias), map_id, position)


def put_flash_second(ids: tuple[int, int], flash_id: int | None) -> tuple[int, int]:
    if flash_id is not None and ids[0] == flash_id and ids[1] != flash_id:
        return ids[1], ids[0]
    return ids


def recommend_spell_ids(data: StaticData, champion_id: int, map_id: int, position: str) -> tuple[int, int] | None:
    game_mode = game_mode_for_map(map_id)
    flash_id = data.spell_id("Flash", game_mode) if game_mode else None
    alias = data.champion_aliases.get(champion_id)
    if game_mode and alias:
        try:
            names = fetch_top_spell_names(slug(alias), map_id, position)
        except (urllib.error.URLError, RemoteDisconnected, OSError):
            names = None
        if names:
            ids = (data.spell_id(names[0], game_mode), data.spell_id(names[1], game_mode))
            if ids[0] is not None and ids[1] is not None:
                ids = put_flash_second((ids[0], ids[1]), flash_id)
                save_spell_ids(champion_id, position, map_id, ids[0], ids[1])
                return ids
    cached = load_spell_ids(champion_id, position, map_id)
    if cached is None:
        return None
    return put_flash_second(cached, flash_id)
