from __future__ import annotations

import time
import sys
import threading
from queue import Empty, Queue
from dataclasses import dataclass
from typing import Any

from .cdragon import StaticData
from .console import champion_thumbnail, divider, log
from .errlog import log_error
from .errors import ClientUnavailable, LolRunesError
from .formatting import format_profile_options
from .lcu import LeagueClient
from .modes import lcu_position
from .opgg import build_page_url, recommend_spell_ids
from .rune_page import name_pages_by_keystone
from .window import hide_console, minimize_console, restore_console


@dataclass(frozen=True)
class ChampSelectSnapshot:
    champion_id: int
    position: str
    map_id: int
    locked: bool


@dataclass(frozen=True)
class WatchConfig:
    lockfile: str | None = None
    poll_seconds: float = 1.0
    apply_on: str = "select"
    fallback_map_id: int = 11
    start_window: str = "normal"
    restore_on: str = "client"


class AutoRuneWatcher:
    def __init__(self, data: StaticData, config: WatchConfig) -> None:
        self.data = data
        self.config = config
        self.client: LeagueClient | None = None
        self.last_phase: str | None = None
        self.last_status: str | None = None
        self.last_applied_key: tuple[int, int] | None = None
        self.last_failed_key: tuple[int, int] | None = None
        self.last_seen_key: tuple[int, int] | None = None
        self.last_thumbnail_key: tuple[int, int] | None = None
        self.next_retry_at = 0.0
        self.champion_names = data.champion_names
        self.commands: Queue[str] = Queue()
        self.input_started = False
        self.window_restored = False

    def run_forever(self) -> None:
        self.apply_start_window_state()
        log("Auto rune watcher started. Press Ctrl+C to stop.", level="ok")
        self.start_input_thread()
        log("Champ select will bind up to 7 recommended profiles onto existing editable rune pages.", level="info")
        while True:
            try:
                self.tick()
            except KeyboardInterrupt:
                log("Stopped by user.", level="warn")
                return
            except LolRunesError as exc:
                self.client = None
                message = f"LCU unavailable: {exc}"
                if message != self.last_status:
                    log_error("LCU unavailable in watcher.", exc)
                self.status(message, level="warn")
            except Exception as exc:  # Keep daemon alive and show enough context for debugging.
                log_error("Unexpected watcher error.", exc)
                self.status(f"Unexpected error: {type(exc).__name__}: {exc}", level="error")
            time.sleep(self.config.poll_seconds)

    def tick(self) -> None:
        client = self.connected_client()
        phase = client.get("/lol-gameflow/v1/gameflow-phase")
        if phase != self.last_phase:
            divider(str(phase), color_name="blue")
            log(f"Gameflow phase: {phase}", level="info")
            self.last_phase = str(phase)
            self.last_status = None
            if phase != "ChampSelect":
                self.last_applied_key = None
                self.last_failed_key = None
                self.last_seen_key = None
                self.last_thumbnail_key = None
                self.next_retry_at = 0.0

        if phase != "ChampSelect":
            self.status("Waiting for champion select...", level="wait")
            return
        self.restore_window_once("champ-select")

        snapshot = champ_select_snapshot(client, self.config.fallback_map_id)
        if snapshot is None:
            self.status("Champ select opened, waiting for local player data...", level="wait")
            return
        if snapshot.champion_id <= 0:
            self.status("Waiting for champion pick...", level="wait")
            return

        champ_name = self.champion_names.get(snapshot.champion_id, f"Champion {snapshot.champion_id}")
        champion_map = (snapshot.champion_id, snapshot.map_id)
        if champion_map != self.last_seen_key:
            divider(f"SELECT {champ_name}", color_name="magenta")
            self.last_seen_key = champion_map
            build_url = build_page_url(self.data, snapshot.champion_id, snapshot.map_id, snapshot.position)
            if build_url:
                log(f"Item build suggestion for {champ_name}: {build_url}", level="info")

        if snapshot.locked and champion_map != self.last_thumbnail_key:
            print(champion_thumbnail(champ_name), flush=True)
            self.last_thumbnail_key = champion_map

        if self.config.apply_on == "lock" and not snapshot.locked:
            self.status(f"{champ_name} selected; waiting for lock...", level="wait")
            return

        self.consume_choice()
        if self.last_applied_key == champion_map:
            self.status(f"Profiles already bound for {champ_name}.", level="ok")
            return

        self.bind_recommendations(client, snapshot, champ_name)

    def bind_recommendations(
        self,
        client: LeagueClient,
        snapshot: ChampSelectSnapshot,
        champ_name: str,
    ) -> None:
        champion_map = (snapshot.champion_id, snapshot.map_id)
        if champion_map == self.last_failed_key and time.time() < self.next_retry_at:
            seconds = int(self.next_retry_at - time.time()) + 1
            self.status(f"Retrying {champ_name} rune recommendation in {seconds}s...", level="warn")
            return

        page_name = f"{champ_name}-"
        log(f"Binding rune profiles: champion={champ_name}, mode-map={snapshot.map_id}", level="apply")
        try:
            pages = client.recommended_pages(snapshot.champion_id, snapshot.position, snapshot.map_id, page_name)
            perk_names = {**self.data.perk_names, **client.local_perk_names()}
            pages = name_pages_by_keystone(champ_name, pages, perk_names)
            print(format_profile_options(pages, self.data, use_color=True), flush=True)
            updated = client.bind_pages(pages, champ_name)
        except Exception as exc:
            self.last_failed_key = champion_map
            self.next_retry_at = time.time() + 8.0
            log_error(f"Apply failed for champion={champ_name}, map={snapshot.map_id}.", exc)
            log(f"Apply failed: {type(exc).__name__}: {exc}", level="error")
            return
        self.last_applied_key = champion_map
        self.last_failed_key = None
        self.next_retry_at = 0.0
        for page in pages[: len(updated)]:
            log(f"Bound page: {page.name}", level="ok")
        log(f"Bound {len(updated)} rune page(s) for {champ_name}.", level="ok")
        self.apply_recommended_spells(client, snapshot, champ_name)

    def apply_recommended_spells(self, client: LeagueClient, snapshot: ChampSelectSnapshot, champ_name: str) -> None:
        try:
            spells = recommend_spell_ids(self.data, snapshot.champion_id, snapshot.map_id, snapshot.position)
            if not spells:
                log(f"No summoner spell recommendation available for {champ_name}.", level="warn")
                return
            client.apply_spells(*spells)
            log(f"Applied summoner spells for {champ_name}: {spells[0]}/{spells[1]}", level="ok")
        except Exception as exc:
            log_error(f"Spell apply failed for champion={champ_name}, map={snapshot.map_id}.", exc)
            log(f"Spell apply failed: {type(exc).__name__}: {exc}", level="warn")

    def connected_client(self) -> LeagueClient:
        if self.client is None:
            self.client = LeagueClient.discover(self.config.lockfile)
            log(f"Connected to League Client on {self.client.base_url}", level="ok")
            self.restore_window_once("client")
        return self.client

    def status(self, message: str, *, level: str = "info") -> None:
        if message != self.last_status:
            log(message, level=level)
            self.last_status = message

    def start_input_thread(self) -> None:
        if self.input_started:
            return
        self.input_started = True

        def read_loop() -> None:
            while True:
                line = sys.stdin.readline()
                if line == "":
                    return
                self.commands.put(line.strip())

        threading.Thread(target=read_loop, daemon=True).start()

    def consume_choice(self) -> int | None:
        choice: int | None = None
        while True:
            try:
                command = self.commands.get_nowait()
            except Empty:
                break
            if not command:
                continue
            if command.isdigit():
                choice = int(command)
                log("Manual profile switching is disabled; profiles are bound to rune pages automatically.", level="info")
            else:
                log(f"Unknown command '{command}'.", level="warn")
        return choice

    def apply_start_window_state(self) -> None:
        if self.config.start_window == "minimized":
            minimize_console()
        elif self.config.start_window == "hidden":
            hide_console()

    def restore_window_once(self, event: str) -> None:
        if self.window_restored:
            return
        if self.config.restore_on == "never":
            return
        if self.config.restore_on == "client" and event != "client":
            return
        if self.config.restore_on == "champ-select" and event != "champ-select":
            return
        restore_console()
        self.window_restored = True


def champ_select_snapshot(client: LeagueClient, fallback_map_id: int = 11) -> ChampSelectSnapshot | None:
    session = client.get("/lol-champ-select/v1/session")
    local_cell_id = session.get("localPlayerCellId")
    member = find_local_member(session, local_cell_id)
    if not member:
        return None

    champion_id = int(member.get("championId") or member.get("championPickIntent") or 0)
    position = lcu_position(member.get("assignedPosition"))
    locked = local_pick_locked(session, local_cell_id)
    map_id = int(session.get("mapId") or current_map_id(client) or fallback_map_id)
    return ChampSelectSnapshot(champion_id, position, map_id, locked)


def find_local_member(session: dict[str, Any], local_cell_id: int | None) -> dict[str, Any] | None:
    for team_key in ("myTeam", "theirTeam"):
        for member in session.get(team_key, []):
            if member.get("cellId") == local_cell_id:
                return member
    return None


def local_pick_locked(session: dict[str, Any], local_cell_id: int | None) -> bool:
    for action_group in session.get("actions", []):
        for action in action_group:
            if action.get("actorCellId") != local_cell_id:
                continue
            if action.get("type") == "pick" and action.get("completed"):
                return True
    return False


def current_map_id(client: LeagueClient) -> int | None:
    try:
        session = client.get("/lol-gameflow/v1/session")
    except ClientUnavailable:
        return None
    game_map = session.get("map") if isinstance(session, dict) else None
    if isinstance(game_map, dict) and game_map.get("id"):
        return int(game_map["id"])
    return None
