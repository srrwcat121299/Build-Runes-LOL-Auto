from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

from PIL import Image, ImageDraw
import pystray

from .cdragon import StaticData, load_static_data
from .console import champion_thumbnail
from .errlog import log_error, start_error_log_session
from .errors import LolRunesError
from .formatting import format_profile_options
from .lcu import LeagueClient
from .opgg import build_page_url, recommend_spell_ids
from .phonebox_build import BuildPublisher
from .rune_page import name_pages_by_keystone
from .single_instance import acquire as acquire_single_instance
from .presentmon_fps import publish_presentmon_fps
from .watcher import ChampSelectSnapshot, champ_select_snapshot


class TrayRuneApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("LOLRunes Auto")
        self.root.geometry("760x520")
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)

        self.log_queue: queue.Queue[str] = queue.Queue()
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.icon: pystray.Icon | None = None
        self.icon_normal = create_icon_image()
        self.icon_alert = create_icon_image(alert=True)

        self.data = StaticData(champions=[], perks=[], styles=[])
        self.client: LeagueClient | None = None
        self.last_phase: str | None = None
        self.last_status: str | None = None
        self.last_applied_key: tuple[int, int] | None = None
        self.last_failed_key: tuple[int, int] | None = None
        self.last_seen_key: tuple[int, int, str] | None = None
        self.last_thumbnail_key: tuple[int, int] | None = None
        self.next_retry_at = 0.0
        self.pending_build_url: str | None = None
        self.blink_on = False
        self.build_publisher = BuildPublisher(self.log)
        self.build_active = False

        self.build_ui()

    def build_ui(self) -> None:
        frame = ttk.Frame(self.root, padding=10)
        frame.pack(fill=tk.BOTH, expand=True)

        self.status = ttk.Label(frame, text="Starting...", anchor="w")
        self.status.pack(fill=tk.X)

        self.text = tk.Text(frame, height=24, wrap=tk.WORD, state=tk.DISABLED, bg="#101318", fg="#d7dde8")
        self.text.pack(fill=tk.BOTH, expand=True, pady=(8, 8))

        controls = ttk.Frame(frame)
        controls.pack(fill=tk.X)
        ttk.Button(controls, text="Hide", command=self.hide_window).pack(side=tk.RIGHT)
        ttk.Button(controls, text="Exit", command=self.exit_app).pack(side=tk.RIGHT, padx=(0, 6))

    def start(self) -> None:
        start_error_log_session()
        self.root.withdraw()
        self.worker = threading.Thread(target=self.watch_loop, daemon=True)
        self.worker.start()
        threading.Thread(target=publish_presentmon_fps, args=(self.stop_event, self.log), daemon=True, name="PhoneBox FPS").start()
        self.icon = pystray.Icon(
            "LOLRunes Auto",
            self.icon_normal,
            "LOLRunes Auto",
            menu=pystray.Menu(
                # Hidden + default: fires on a plain left-click of the tray icon (no menu shown),
                # instead of only being reachable through the right-click menu.
                pystray.MenuItem(
                    "Open Recommended Build",
                    lambda icon, item: self.open_pending_build(),
                    default=True,
                    visible=False,
                ),
                pystray.MenuItem("Show", lambda icon, item: self.root.after(0, self.show_window)),
                pystray.MenuItem("Hide", lambda icon, item: self.root.after(0, self.hide_window)),
                pystray.MenuItem("Exit", lambda icon, item: self.root.after(0, self.exit_app)),
            ),
        )
        threading.Thread(target=self.icon.run, daemon=True).start()
        self.root.after(100, self.drain_logs)
        self.root.mainloop()

    def watch_loop(self) -> None:
        self.log("Starting tray watcher.")
        try:
            self.data = load_static_data()
        except Exception as exc:
            log_error("Static data unavailable.", exc)
            self.log(f"Static data unavailable: {type(exc).__name__}: {exc}")
        champion_names = self.data.champion_names

        while not self.stop_event.is_set():
            try:
                if self.client is None:
                    self.client = LeagueClient.discover()
                    self.log(f"Connected to League Client: {self.client.base_url}")

                phase = self.client.get("/lol-gameflow/v1/gameflow-phase")
                if phase != self.last_phase:
                    self.log_divider(str(phase))
                    self.log(f"Gameflow phase: {phase}")
                    self.last_phase = str(phase)
                    self.last_status = None
                    if phase in ("None", "Lobby", "Matchmaking", "ReadyCheck", "PreEndOfGame", "EndOfGame"):
                        self.clear_phonebox_build()
                    if phase != "ChampSelect":
                        self.last_applied_key = None
                        self.last_failed_key = None
                        self.last_seen_key = None
                        self.last_thumbnail_key = None
                        self.next_retry_at = 0.0
                        if self.pending_build_url:
                            self.pending_build_url = None

                if phase == "ChampSelect":
                    snapshot = champ_select_snapshot(self.client)
                    if snapshot and snapshot.champion_id > 0:
                        champ_name = champion_names.get(snapshot.champion_id, f"Champion {snapshot.champion_id}")
                        self.handle_champion(snapshot, champ_name)
                    else:
                        if snapshot is not None:
                            self.clear_phonebox_build()
                            self.last_seen_key = None
                        self.status_once("Champ select opened, waiting for local player data...")
                else:
                    self.status_once("Waiting for champion select...")
            except LolRunesError as exc:
                self.client = None
                message = f"Waiting... League Client is not connected: {exc}"
                if message != self.last_status:
                    log_error("League Client unavailable.", exc)
                self.status_once(message)
            except Exception as exc:
                log_error("Unexpected tray watcher error.", exc)
                self.status_once(f"Unexpected error: {type(exc).__name__}: {exc}")
            self.update_tray_icon_blink()
            time.sleep(1.0)

    def handle_champion(self, snapshot: ChampSelectSnapshot, champ_name: str) -> None:
        assert self.client is not None
        champion_map = (snapshot.champion_id, snapshot.map_id)
        selection = (*champion_map, snapshot.position)
        if selection != self.last_seen_key:
            self.log_divider(f"SELECT {champ_name}")
            self.last_seen_key = selection
            self.set_pending_build_link(snapshot, champ_name)

        if snapshot.locked and champion_map != self.last_thumbnail_key:
            self.log(champion_thumbnail(champ_name))
            self.last_thumbnail_key = champion_map

        if self.last_applied_key == champion_map:
            self.status_once(f"Profiles already bound for {champ_name}.")
            return
        self.bind_recommendations(snapshot, champ_name)

    def bind_recommendations(self, snapshot: ChampSelectSnapshot, champ_name: str) -> None:
        assert self.client is not None
        champion_map = (snapshot.champion_id, snapshot.map_id)
        if champion_map == self.last_failed_key and time.time() < self.next_retry_at:
            return

        self.log(f"=> Binding rune profiles: champion={champ_name}, mode-map={snapshot.map_id}")
        try:
            pages = self.client.recommended_pages(snapshot.champion_id, snapshot.position, snapshot.map_id, f"{champ_name}-")
            perk_names = {**self.data.perk_names, **self.client.local_perk_names()}
            pages = name_pages_by_keystone(champ_name, pages, perk_names)
            self.log(format_profile_options(pages, self.data, use_color=False))
            updated = self.client.bind_pages(pages, champ_name)
        except Exception as exc:
            self.last_failed_key = champion_map
            self.next_retry_at = time.time() + 8.0
            log_error(f"Apply failed for champion={champ_name}, map={snapshot.map_id}.", exc)
            self.log(f"XX Apply failed: {type(exc).__name__}: {exc}")
            return

        self.last_applied_key = champion_map
        self.last_failed_key = None
        self.next_retry_at = 0.0
        for page in pages[: len(updated)]:
            self.log(f"OK Bound page: {page.name}")
        self.log(f"OK Bound {len(updated)} rune page(s) for {champ_name}.")
        self.apply_recommended_spells(snapshot, champ_name)

    def apply_recommended_spells(self, snapshot: ChampSelectSnapshot, champ_name: str) -> None:
        assert self.client is not None
        try:
            spells = recommend_spell_ids(self.data, snapshot.champion_id, snapshot.map_id, snapshot.position)
            if not spells:
                self.log(f".. No summoner spell recommendation available for {champ_name}.")
                return
            self.client.apply_spells(*spells)
            self.log(f"OK Applied summoner spells for {champ_name}: {spells[0]}/{spells[1]}")
        except Exception as exc:
            log_error(f"Spell apply failed for champion={champ_name}, map={snapshot.map_id}.", exc)
            self.log(f".. Spell apply failed: {type(exc).__name__}: {exc}")

    def set_pending_build_link(self, snapshot: ChampSelectSnapshot, champ_name: str) -> None:
        url = build_page_url(self.data, snapshot.champion_id, snapshot.map_id, snapshot.position)
        self.pending_build_url = url
        self.blink_on = False
        self.build_active = True
        self.build_publisher.submit({"champion": champ_name, "position": snapshot.position, "mapId": snapshot.map_id, "url": url})
        if url:
            self.log(f".. Item build suggestion ready for {champ_name}: {url}")
        else:
            self.log(f".. No item build page available for {champ_name} on this mode.")

    def clear_phonebox_build(self) -> None:
        if self.build_active:
            self.build_active = False
            self.build_publisher.submit(None)

    def open_pending_build(self) -> None:
        url = self.pending_build_url
        if not url:
            return
        webbrowser.open(url)
        self.log(f"OK Opened item build: {url}")
        self.pending_build_url = None

    def update_tray_icon_blink(self) -> None:
        if not self.icon:
            return
        if not self.pending_build_url:
            if self.icon.icon is not self.icon_normal:
                self.icon.icon = self.icon_normal
            return
        self.blink_on = not self.blink_on
        self.icon.icon = self.icon_alert if self.blink_on else self.icon_normal

    def status_once(self, message: str) -> None:
        if message != self.last_status:
            self.log(message)
            self.last_status = message

    def log_divider(self, title: str) -> None:
        self.log("-" * 24 + f" {title} " + "-" * 24)

    def log(self, message: str) -> None:
        self.log_queue.put(message)

    def drain_logs(self) -> None:
        while True:
            try:
                message = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self.status.configure(text=message.splitlines()[0][:120])
            self.text.configure(state=tk.NORMAL)
            self.text.insert(tk.END, message + "\n")
            self.text.see(tk.END)
            self.text.configure(state=tk.DISABLED)
        self.root.after(100, self.drain_logs)

    def show_window(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def hide_window(self) -> None:
        self.root.withdraw()

    def exit_app(self) -> None:
        self.stop_event.set()
        if self.icon:
            self.icon.stop()
        self.root.destroy()


def create_icon_image(alert: bool = False) -> Image.Image:
    image = Image.new("RGBA", (64, 64), (16, 19, 24, 255))
    draw = ImageDraw.Draw(image)
    fill = (255, 140, 0, 255) if alert else (120, 64, 255, 255)
    draw.rounded_rectangle((8, 8, 56, 56), radius=10, fill=fill)
    draw.text((18, 22), "LR", fill=(255, 255, 255, 255))
    return image


def main() -> None:
    if not acquire_single_instance():
        return  # another copy is already in the tray
    TrayRuneApp().start()


if __name__ == "__main__":
    main()
