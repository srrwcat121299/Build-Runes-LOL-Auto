from __future__ import annotations

import os
import subprocess
import time
import urllib.error
from dataclasses import dataclass, replace
from http.client import RemoteDisconnected
from pathlib import Path
from typing import Any

from .errors import ClientUnavailable, RecommendationUnavailable
from .http import HttpClient
from .profile_cache import load_profiles, save_profiles
from .rune_page import RunePage, normalize_page

MAX_BOUND_PROFILES = 7


@dataclass(frozen=True)
class Lockfile:
    process_name: str
    pid: str
    port: int
    password: str
    protocol: str


COMMON_INSTALL_DIRS = [
    Path("C:/Riot Games/League of Legends"),
    Path("D:/Riot Games/League of Legends"),
]


class LeagueClient:
    def __init__(self, lockfile: Lockfile) -> None:
        self.lockfile = lockfile
        self.http = HttpClient(verify_tls=False)
        self.base_url = f"{lockfile.protocol}://127.0.0.1:{lockfile.port}"
        self.auth = ("riot", lockfile.password)

    @classmethod
    def discover(cls, path: str | None = None) -> "LeagueClient":
        lockfile = read_lockfile(path)
        return cls(lockfile)

    def get(self, path: str) -> Any:
        resp = self._request("GET", path)
        if resp.status >= 400:
            raise ClientUnavailable(f"LCU GET {path} failed with HTTP {resp.status}: {resp.body}")
        return resp.body

    def post(self, path: str, body: Any) -> Any:
        resp = self._request("POST", path, body=body)
        if resp.status >= 400:
            raise ClientUnavailable(f"LCU POST {path} failed with HTTP {resp.status}: {resp.body}")
        return resp.body

    def patch(self, path: str, body: Any) -> Any:
        resp = self._request("PATCH", path, body=body)
        if resp.status >= 400:
            raise ClientUnavailable(f"LCU PATCH {path} failed with HTTP {resp.status}: {resp.body}")
        return resp.body

    def delete(self, path: str) -> None:
        resp = self._request("DELETE", path)
        if resp.status >= 400:
            raise ClientUnavailable(f"LCU DELETE {path} failed with HTTP {resp.status}: {resp.body}")

    def _request(self, method: str, path: str, body: Any = None):
        try:
            return self.http.request(method, f"{self.base_url}{path}", body=body, auth=self.auth)
        except (urllib.error.URLError, RemoteDisconnected, OSError) as exc:
            raise ClientUnavailable(f"LCU {method} {path} connection failed: {exc}") from exc

    def recommended_page(self, champion_id: int, position: str, map_id: int, name: str) -> RunePage:
        pages = self.recommended_pages(champion_id, position, map_id, name)
        if pages:
            return pages[0]
        raise RecommendationUnavailable(f"No LCU recommendation found for champion={champion_id}, position={position}, map={map_id}.")

    def recommended_pages(self, champion_id: int, position: str, map_id: int, name: str) -> list[RunePage]:
        positions = recommendation_positions(position)
        candidates = []
        for candidate_position in positions:
            candidates.extend(
                [
                    f"/lol-perks/v1/recommended-pages/champion/{champion_id}/position/{candidate_position}/map/{map_id}",
                    f"/lol-perks/v1/recommended-pages/{champion_id}/{candidate_position}/{map_id}",
                    f"/lol-perks/v1/recommended-pages?championId={champion_id}&position={candidate_position}&mapId={map_id}",
                ]
            )
        errors: list[str] = []
        collected: list[RunePage] = []
        for path in candidates:
            try:
                resp = self._request("GET", path)
            except ClientUnavailable as exc:
                errors.append(f"{path}: {exc}")
                refreshed = read_lockfile()
                if refreshed != self.lockfile:
                    self.lockfile = refreshed
                    self.base_url = f"{refreshed.protocol}://127.0.0.1:{refreshed.port}"
                    self.auth = ("riot", refreshed.password)
                    resp = self._request("GET", path)
                else:
                    continue
            if resp.status >= 400:
                errors.append(f"{path}: HTTP {resp.status}")
                continue
            pages = pick_pages(resp.body)
            normalized: list[RunePage] = []
            for index, page in enumerate(pages, start=1):
                try:
                    normalized.append(normalize_page(page, f"{name} #{index}" if len(pages) > 1 else name))
                except ValueError as exc:
                    errors.append(f"{path}: {exc}")
            if normalized:
                collected.extend(normalized)
        if collected:
            result = rename_pages(fill_profile_pages(collected, MAX_BOUND_PROFILES), name)
            save_profiles(champion_id, position, map_id, result)
            return result

        cached = load_profiles(champion_id, position, map_id, name)
        if cached:
            return cached
        raise RecommendationUnavailable("No LCU recommendation found and no local cache is available. Tried: " + "; ".join(errors))

    def apply_page(self, page: RunePage) -> dict[str, Any]:
        pages = self.get_pages_ready()
        payload = page.to_lcu_payload()
        reusable = current_editable_page(pages) or reusable_page(pages)
        if not reusable:
            raise ClientUnavailable("Cannot apply runes because no editable rune page is available.")
        payload["id"] = reusable["id"]
        updated = self._request("PUT", f"/lol-perks/v1/pages/{reusable['id']}", body=payload)
        if updated.status >= 400:
            raise ClientUnavailable(
                f"LCU PUT /lol-perks/v1/pages/{reusable['id']} failed with HTTP {updated.status}: {updated.body}"
            )
        return updated.body

    def bind_pages(self, pages: list[RunePage], champion_name: str, limit: int = MAX_BOUND_PROFILES) -> list[dict[str, Any]]:
        lcu_pages = self.get_pages_ready()
        targets = bindable_pages(lcu_pages, champion_name)[:limit]
        if not targets:
            raise ClientUnavailable("Cannot bind runes because no editable rune page is available.")
        selected = pages[: len(targets)]
        if not selected:
            raise ClientUnavailable("Cannot bind runes because no rune profiles are available.")

        updated_pages: list[dict[str, Any]] = []
        for index, (profile, target) in enumerate(zip(selected, targets)):
            payload = profile.to_lcu_payload(current=index == 0)
            payload["id"] = target["id"]
            updated = self._request("PUT", f"/lol-perks/v1/pages/{target['id']}", body=payload)
            if updated.status >= 400:
                raise ClientUnavailable(
                    f"LCU PUT /lol-perks/v1/pages/{target['id']} failed with HTTP {updated.status}: {updated.body}"
                )
            updated_pages.append(updated.body)
        return updated_pages

    def apply_spells(self, spell1_id: int, spell2_id: int) -> None:
        self.patch("/lol-champ-select/v1/session/my-selection", {"spell1Id": spell1_id, "spell2Id": spell2_id})

    def local_perk_names(self) -> dict[int, str]:
        try:
            perks = self.get("/lol-game-data/assets/v1/perks.json")
        except ClientUnavailable:
            return {}
        if not isinstance(perks, list):
            return {}
        names: dict[int, str] = {}
        for perk in perks:
            if not isinstance(perk, dict):
                continue
            perk_id = perk.get("id")
            name = perk.get("name")
            if isinstance(perk_id, int | str) and str(perk_id).isdigit() and name:
                names[int(perk_id)] = str(name)
        return names

    def get_pages_ready(self, attempts: int = 5, delay_seconds: float = 0.25) -> list[dict[str, Any]]:
        pages: list[dict[str, Any]] = []
        for attempt in range(attempts):
            pages = self.get("/lol-perks/v1/pages")
            if pages:
                return pages
            if attempt < attempts - 1:
                time.sleep(delay_seconds)
        return pages


def pick_page(body: Any) -> dict[str, Any] | None:
    pages = pick_pages(body)
    return pages[0] if pages else None


def pick_pages(body: Any) -> list[dict[str, Any]]:
    if isinstance(body, list):
        return [item for item in body if isinstance(item, dict)]
    if not isinstance(body, dict):
        return []
    for key in ("pages", "recommendedPages", "recommendations", "runePages"):
        value = body.get(key)
        if isinstance(value, list) and value:
            return [item for item in value if isinstance(item, dict)]
    if any(key in body for key in ("selectedPerkIds", "perkIds", "primaryStyleId", "primaryPerkStyleId", "perks")):
        return [body]
    return []


def recommendation_positions(position: str) -> list[str]:
    ordered = [position.upper() if position else "NONE", "MIDDLE", "TOP", "JUNGLE", "BOTTOM", "UTILITY", "NONE"]
    result: list[str] = []
    for value in ordered:
        if value not in result:
            result.append(value)
    return result


def is_max_pages_response(body: Any) -> bool:
    if not isinstance(body, dict):
        return False
    message = str(body.get("message", "")).lower()
    return "max pages reached" in message


def current_editable_page(pages: list[dict[str, Any]]) -> dict[str, Any] | None:
    for page in pages:
        if page.get("current") and is_editable_page(page):
            return page
    return None


def reusable_page(pages: list[dict[str, Any]]) -> dict[str, Any] | None:
    auto_pages = [
        page
        for page in pages
        if is_editable_page(page) and str(page.get("name", "")).lower().startswith("auto ")
    ]
    if auto_pages:
        return oldest_page(auto_pages)

    editable_pages = [
        page
        for page in pages
        if is_editable_page(page) and not page.get("isTemporary", False)
    ]
    return oldest_page(editable_pages)


def bindable_pages(pages: list[dict[str, Any]], champion_name: str) -> list[dict[str, Any]]:
    prefix = f"{champion_name}-".lower()
    legacy_prefix = f"[{champion_name}]".lower()
    editable_pages = [
        page
        for page in pages
        if is_editable_page(page) and not page.get("isTemporary", False)
    ]
    return sorted(
        editable_pages,
        key=lambda page: (
            0 if str(page.get("name", "")).lower().startswith(prefix) else 1,
            0 if str(page.get("name", "")).lower().startswith(legacy_prefix) else 1,
            int(page.get("lastModified", 0) or 0),
        ),
    )


def is_editable_page(page: dict[str, Any]) -> bool:
    if page.get("isDeletable") is False:
        return False
    if page.get("isEditable") is False:
        return False
    return True


def oldest_page(pages: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not pages:
        return None
    return sorted(pages, key=lambda page: int(page.get("lastModified", 0) or 0))[0]


def unique_keystone_pages(pages: list[RunePage]) -> list[RunePage]:
    seen: set[int] = set()
    unique: list[RunePage] = []
    for page in pages:
        keystone = page.selected_perk_ids[0] if page.selected_perk_ids else 0
        if keystone in seen:
            continue
        seen.add(keystone)
        unique.append(page)
    return unique


def prioritized_profile_pages(pages: list[RunePage], limit: int = MAX_BOUND_PROFILES) -> list[RunePage]:
    selected: list[RunePage] = []
    selected_ids: set[int] = set()
    seen_keystones: set[int] = set()
    seen_keystone_secondary: set[tuple[int, int]] = set()
    seen_signatures: set[tuple[int, int, tuple[int, ...]]] = set()

    def add(page: RunePage) -> bool:
        if id(page) in selected_ids or len(selected) >= limit:
            return False
        selected.append(page)
        selected_ids.add(id(page))
        keystone = page.selected_perk_ids[0] if page.selected_perk_ids else 0
        seen_keystones.add(keystone)
        seen_keystone_secondary.add((keystone, page.sub_style_id))
        seen_signatures.add(page_signature(page))
        return True

    for page in pages:
        keystone = page.selected_perk_ids[0] if page.selected_perk_ids else 0
        if keystone not in seen_keystones:
            add(page)

    for page in pages:
        keystone = page.selected_perk_ids[0] if page.selected_perk_ids else 0
        if (keystone, page.sub_style_id) not in seen_keystone_secondary:
            add(page)

    for page in pages:
        if page_signature(page) not in seen_signatures:
            add(page)

    return sort_by_popularity(selected, pages)


def fill_profile_pages(pages: list[RunePage], limit: int = MAX_BOUND_PROFILES) -> list[RunePage]:
    selected = prioritized_profile_pages(pages, limit)
    if not selected or len(selected) >= limit:
        return selected

    index = 0
    while len(selected) < limit:
        selected.append(selected[index % len(selected)])
        index += 1
    return selected


def sort_by_popularity(selected: list[RunePage], source: list[RunePage]) -> list[RunePage]:
    first_index: dict[tuple[int, int, tuple[int, ...]], int] = {}
    for index, page in enumerate(source):
        first_index.setdefault(page_signature(page), index)
    return sorted(selected, key=lambda page: first_index.get(page_signature(page), len(source)))


def page_signature(page: RunePage) -> tuple[int, int, tuple[int, ...]]:
    return (page.primary_style_id, page.sub_style_id, tuple(page.selected_perk_ids))


def rename_pages(pages: list[RunePage], base_name: str) -> list[RunePage]:
    if len(pages) == 1:
        return [replace(pages[0], name=base_name)]
    return [replace(page, name=f"{base_name} #{index}") for index, page in enumerate(pages, start=1)]


def read_lockfile(path: str | None = None) -> Lockfile:
    candidates: list[Path] = []
    if path:
        supplied = Path(path)
        candidates.append(supplied / "lockfile" if supplied.is_dir() else supplied)
    if os.environ.get("LOL_INSTALL_DIR"):
        candidates.append(Path(os.environ["LOL_INSTALL_DIR"]) / "lockfile")
    candidates.extend(base / "lockfile" for base in COMMON_INSTALL_DIRS)
    discovered = discover_lockfile_from_process()
    if discovered:
        candidates.append(discovered)

    for candidate in candidates:
        if candidate.exists():
            parts = candidate.read_text(encoding="utf-8").strip().split(":")
            if len(parts) != 5:
                raise ClientUnavailable(f"Invalid lockfile format: {candidate}")
            return Lockfile(parts[0], parts[1], int(parts[2]), parts[3], parts[4])
    raise ClientUnavailable(
        "League Client lockfile not found. Open League Client or pass --lockfile /path/to/lockfile."
    )


def discover_lockfile_from_process() -> Path | None:
    if os.name != "nt":
        return None
    command = [
        "powershell",
        "-NoProfile",
        "-Command",
        "(Get-CimInstance Win32_Process -Filter \"name='LeagueClientUx.exe' OR name='LeagueClient.exe'\" | "
        "Select-Object -First 1 -ExpandProperty ExecutablePath)",
    ]
    kwargs: dict[str, Any] = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=3, check=False, **kwargs)
    except (OSError, subprocess.SubprocessError):
        return None
    executable = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
    if not executable:
        return None
    lockfile = Path(executable).parent / "lockfile"
    return lockfile if lockfile.exists() else None
