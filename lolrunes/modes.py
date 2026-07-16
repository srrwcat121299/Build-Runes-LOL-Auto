from __future__ import annotations

MODE_MAP_IDS = {
    "classic": 11,
    "ranked": 11,
    "normal": 11,
    "aram": 12,
    "arena": 30,
    "swiftplay": 11,
}

ROLE_ALIASES = {
    "top": "TOP",
    "jungle": "JUNGLE",
    "jg": "JUNGLE",
    "middle": "MIDDLE",
    "mid": "MIDDLE",
    "bottom": "BOTTOM",
    "bot": "BOTTOM",
    "adc": "BOTTOM",
    "support": "UTILITY",
    "sup": "UTILITY",
    "utility": "UTILITY",
    "none": "NONE",
}

LCU_POSITIONS = {
    "TOP": "TOP",
    "JUNGLE": "JUNGLE",
    "MIDDLE": "MIDDLE",
    "BOTTOM": "BOTTOM",
    "UTILITY": "UTILITY",
    "": "NONE",
}


def map_id(mode: str) -> int:
    key = mode.lower()
    if key not in MODE_MAP_IDS:
        raise ValueError(f"Unsupported mode '{mode}'. Supported: {', '.join(sorted(MODE_MAP_IDS))}")
    return MODE_MAP_IDS[key]


def role(value: str) -> str:
    key = value.lower()
    if key not in ROLE_ALIASES:
        raise ValueError(f"Unsupported role '{value}'. Supported: {', '.join(sorted(ROLE_ALIASES))}")
    return ROLE_ALIASES[key]


def lcu_position(value: str | None) -> str:
    if value is None or value.strip() == "":
        return "NONE"
    normalized = value.upper()
    if normalized in LCU_POSITIONS:
        return LCU_POSITIONS[normalized]
    return role(value)
