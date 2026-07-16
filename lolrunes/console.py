from __future__ import annotations

import os
import sys
from datetime import datetime


RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
COLORS = {
    "cyan": "\033[36m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "red": "\033[31m",
    "magenta": "\033[35m",
    "blue": "\033[34m",
    "white": "\033[37m",
}

THUMB_COLORS = ["cyan", "green", "yellow", "magenta", "blue"]


def color(text: str, name: str, *, bold: bool = False) -> str:
    if os.environ.get("NO_COLOR"):
        return text
    prefix = COLORS.get(name, "")
    if bold:
        prefix = BOLD + prefix
    return f"{prefix}{text}{RESET}" if prefix else text


def log(message: str, *, level: str = "info", marker: str | None = None) -> None:
    stamp = datetime.now().strftime("%H:%M:%S")
    styles = {
        "info": ("cyan", "::"),
        "wait": ("yellow", ".."),
        "ok": ("green", "OK"),
        "warn": ("yellow", "!!"),
        "error": ("red", "XX"),
        "apply": ("magenta", "=>"),
    }
    color_name, default_marker = styles.get(level, styles["info"])
    tag = marker or default_marker
    print(f"{color(f'[{stamp}]', 'blue')} {color(tag, color_name, bold=True)} {message}", flush=True)


def banner() -> None:
    line = color("=" * 72, "cyan")
    print(line, flush=True)
    print(color(" LOLRUNES AUTO", "magenta", bold=True) + color("  watch champ select, apply runes", "white"), flush=True)
    print(line, flush=True)


def divider(title: str | None = None, *, color_name: str = "cyan") -> None:
    width = 72
    if title:
        label = f" {title} "
        side = max(2, (width - len(label)) // 2)
        line = ("-" * side) + label + ("-" * max(2, width - side - len(label)))
    else:
        line = "-" * width
    print(color(line, color_name), flush=True)


def champion_thumbnail(champion_name: str) -> str:
    accent = THUMB_COLORS[sum(ord(char) for char in champion_name) % len(THUMB_COLORS)]
    title = champion_name.upper()[:24]
    initials = "".join(part[0] for part in champion_name.split() if part)[:3].upper() or "LOL"
    lines = [
        "+--------------------------+",
        "|        CHAMP LOCK        |",
        "|                          |",
        f"|          {initials:^6}          |",
        "|                          |",
        f"| {title:^24} |",
        "+--------------------------+",
    ]
    return "\n".join(color(line, accent, bold=index in (0, 3, 6)) for index, line in enumerate(lines))


def configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
