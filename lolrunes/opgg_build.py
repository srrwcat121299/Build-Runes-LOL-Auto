from __future__ import annotations

import re
from html import unescape
from urllib.parse import urlsplit

from .http import HttpClient


TABLES = {
    "SkillOrder Table": "skills",
    "Items Table": "starter",
    "Boots Table": "boots",
    "Builds Table": "core",
    "Depth 4 Items Table": "fourth",
    "Depth 5 Items Table": "fifth",
    "Depth 6 Items Table": "sixth",
}


def text(html: str) -> str:
    return unescape(re.sub(r"<[^>]+>", "", html)).strip()


def icons(cell: str) -> list[dict[str, str]]:
    result = []
    for image in re.findall(r"<img\b[^>]*>", cell):
        attrs = dict(re.findall(r'\b(src|alt)="([^"]*)"', image))
        src, label = map(unescape, (attrs.get("src", ""), attrs.get("alt", "")))
        parts = urlsplit(src)
        if label and parts.scheme == "https" and parts.netloc == "opgg-static.akamaized.net":
            result.append({"src": src, "name": label})
    return result[:8]


def parse_build(html: str) -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    for table in re.findall(r"<table\b[^>]*>.*?</table>", html, re.S):
        caption = re.search(r"<caption\b[^>]*>(.*?)</caption>", table, re.S)
        section = TABLES.get(text(caption[1])) if caption else None
        if not section or section in result:
            continue
        rows = []
        body = table.partition("<tbody")[2]
        for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, re.S)[:5]:
            cells = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S)
            if len(cells) < 2:
                continue
            row = {"icons": icons(cells[0])}
            if section == "skills":
                order = re.findall(r'<strong\b[^>]*\btranslate="no"[^>]*>\s*([QWER])\s*</strong>', cells[0])
                if not order:
                    continue
                row["order"] = order[-18:]
            elif not row["icons"]:
                continue
            stats = ("win",) if section in ("fourth", "fifth", "sixth") else ("pick", "win")
            for label, cell in zip(stats, cells[1:]):
                rate = re.search(r"\d+(?:[.,]\d+)?\s*%", text(cell))
                if rate:
                    row[label] = rate[0]
            rows.append(row)
        if rows:
            result[section] = rows
    return result


def fetch_build(url: str) -> dict[str, list[dict]]:
    response = HttpClient(timeout=7).request("GET", url)
    return parse_build(response.body) if response.status == 200 and isinstance(response.body, str) else {}
