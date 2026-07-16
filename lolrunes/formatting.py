from __future__ import annotations

from .cdragon import StaticData
from .console import color
from .rune_page import RunePage


def format_page(page: RunePage, data: StaticData, *, use_color: bool = False) -> str:
    style_names = data.style_names
    perk_names = data.perk_names
    def c(text: str, name: str, bold: bool = False) -> str:
        return color(text, name, bold=bold) if use_color else text

    lines = [
        f"{c('Page', 'cyan', True)}      {page.name}",
        f"{c('Primary', 'cyan', True)}   {style_names.get(page.primary_style_id, str(page.primary_style_id))}",
        f"{c('Secondary', 'cyan', True)} {style_names.get(page.sub_style_id, str(page.sub_style_id))}",
        c("Runes", "cyan", True),
    ]
    lines.extend(f"  {c('>', 'magenta', True)} {perk_names.get(perk, str(perk))} {c(f'({perk})', 'blue')}" for perk in page.selected_perk_ids)
    return "\n".join(lines)


def format_profile_options(pages: list[RunePage], data: StaticData, *, use_color: bool = False) -> str:
    style_names = data.style_names
    perk_names = data.perk_names

    def c(text: str, name: str, bold: bool = False) -> str:
        return color(text, name, bold=bold) if use_color else text

    lines = [c("Available profiles", "cyan", True)]
    for index, page in enumerate(pages, start=1):
        keystone_id = page.selected_perk_ids[0] if page.selected_perk_ids else 0
        keystone = perk_names.get(keystone_id, str(keystone_id))
        primary = style_names.get(page.primary_style_id, str(page.primary_style_id))
        secondary = style_names.get(page.sub_style_id, str(page.sub_style_id))
        lines.append(
            f"  {c(str(index), 'magenta', True)}. "
            f"{c(keystone, 'yellow', True)} | {primary} + {secondary}"
        )
    return "\n".join(lines)
