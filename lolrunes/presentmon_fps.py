"""Game FPS for PhoneBox from PresentMon (ETW): any DirectX/Vulkan/OpenGL game, no injection, no OSD, anti-cheat safe.

The measured game is picked automatically (GameTracker). PresentMon needs an elevated process to see
processes started elevated or under another account (e.g. League when Riot Client runs as admin).
"""
from __future__ import annotations

import csv
import ctypes
import os
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from .errlog import log_error
from .http import HttpClient
from .phonebox_build import AGENT


FPS_PATH = f"{AGENT}/api/push/game-fps"
GAMING_PAGE = f"{AGENT}/api/goto/gaming?countdown=0"
SESSION = "PhoneBox-Game-FPS"
# Apps that render frames but are not games. Lower-case exe names; extend with fps-exclude.txt next to the app.
NON_GAMES = frozenset((
    # Windows shell
    "dwm.exe", "explorer.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
    "textinputhost.exe", "applicationframehost.exe", "lockapp.exe", "windowsterminal.exe", "conhost.exe",
    "snippingtool.exe", "screenclippinghost.exe",
    # Browsers, editors, chat, media, office
    "chrome.exe", "msedge.exe", "msedgewebview2.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe",
    "code.exe", "cursor.exe", "claude.exe", "chatgpt.exe", "codex.exe", "devenv.exe", "idea64.exe", "pycharm64.exe",
    "discord.exe", "slack.exe", "ms-teams.exe", "teams.exe", "zoom.exe", "telegram.exe", "zalo.exe",
    "spotify.exe", "vlc.exe", "potplayermini64.exe", "mpc-hc64.exe", "obs64.exe",
    "olk.exe", "outlook.exe", "winword.exe", "excel.exe", "powerpnt.exe",
    # Launchers and game clients (their UI renders, the game itself is a separate exe)
    "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe", "epicwebhelper.exe", "battle.net.exe",
    "eadesktop.exe", "ubisoftconnect.exe", "riot client.exe", "riotclientux.exe", "riotclientuxrender.exe",
    "leagueclient.exe", "leagueclientux.exe", "leagueclientuxrender.exe",
    # Overlays and tools
    "op.gg.exe", "overwolf.exe", "nvidia overlay.exe", "nvidia app.exe", "msiafterburner.exe", "rtss.exe",
    "g-menu.exe", "openrgb.exe", "lolrunesauto.exe", "presentmon.exe",
))
MIN_GAME_FPS = 10        # the foreground app must render at least this fast to count as a game
ACTIVE_SECONDS = 1.0     # a candidate must have presented within this window
# Intel's console build (github.com/GameTechDev/PresentMon) placed next to the app.
# NVIDIA FrameView's bundled PresentMon_x64.exe does not run standalone (exit 1 even elevated).
APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
PRESENTMON_CANDIDATES = (
    os.environ.get("PRESENTMON_PATH", ""),
    str(APP_DIR / "PresentMon.exe"),
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\LOLRunesAuto\PresentMon.exe"),
)
# Raw present-to-present interval first: that is what RTSS measures by hooking Present().
# The others are fallbacks for PresentMon builds that renamed or dropped the v1 column.
FRAMETIME_COLUMNS = ("MsBetweenPresents", "FrameTime", "MsBetweenAppStart")
AVERAGING_MS = 1000.0  # RTSS "Framerate averaging interval" default
BIN_MS = 0.05
MAX_FRAME_MS = 1000.0
IDLE_SECONDS = 2.5
RETRY_SECONDS = 30.0


def find_presentmon() -> Path | None:
    for candidate in PRESENTMON_CANDIDATES:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return None


def load_exclusions() -> frozenset[str]:
    """Built-in non-games plus one exe name per line from fps-exclude.txt next to the app (# = comment)."""
    extra = set()
    try:
        for line in (APP_DIR / "fps-exclude.txt").read_text(encoding="utf-8").splitlines():
            name = line.split("#", 1)[0].strip().lower()
            if name:
                extra.add(name)
    except OSError:
        pass
    return NON_GAMES | extra


def foreground_window() -> tuple[int, str]:
    """(pid, title) of the foreground window, or (0, '')."""
    if sys.platform != "win32":
        return 0, ""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0, ""
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return pid.value, buffer.value.strip()


class _Presenter:
    __slots__ = ("app", "last", "bucket_start", "bucket_frames", "rate")

    def __init__(self, app: str, now: float) -> None:
        self.app = app
        self.last = now
        self.bucket_start = now
        self.bucket_frames = 0
        self.rate = 0.0


class GameTracker:
    """Picks the game to measure: the foreground app that is rendering, like RTSS picks the hooked 3D app.

    Alt-tabbing to an excluded app (browser, Discord...) keeps the last game while it still renders.
    """

    def __init__(self, excluded: frozenset[str] = NON_GAMES) -> None:
        self.excluded = excluded
        self.presenters: dict[int, _Presenter] = {}
        self.target: int | None = None
        self.title = ""

    def frame(self, app: str, pid: int, now: float) -> bool:
        """Record one presented frame; True if it belongs to the current target."""
        entry = self.presenters.get(pid)
        if entry is None or entry.app != app:
            entry = self.presenters[pid] = _Presenter(app, now)
        entry.last = now
        entry.bucket_frames += 1
        if now - entry.bucket_start >= 1.0:
            entry.rate = entry.bucket_frames / (now - entry.bucket_start)
            entry.bucket_start = now
            entry.bucket_frames = 0
        return pid == self.target

    def is_game(self, pid: int, now: float) -> bool:
        entry = self.presenters.get(pid)
        if entry is None or now - entry.last > ACTIVE_SECONDS:
            return False
        if entry.app.startswith("<") or entry.app.lower() in self.excluded:
            return False
        return max(entry.rate, entry.bucket_frames) >= MIN_GAME_FPS

    def choose(self, foreground_pid: int, title: str, now: float) -> bool:
        """Update the target; True when it changed to a new game (or to none)."""
        for pid in [pid for pid, entry in self.presenters.items() if now - entry.last > 10]:
            del self.presenters[pid]
        if foreground_pid and foreground_pid != self.target and self.is_game(foreground_pid, now):
            self.target = foreground_pid
            entry = self.presenters[foreground_pid]
            self.title = title or entry.app.rsplit(".", 1)[0]
            return True
        if self.target is not None:
            entry = self.presenters.get(self.target)
            if entry is None or now - entry.last > IDLE_SECONDS:
                self.target = None
                self.title = ""
                return True
        return False


class FrameStats:
    """Frame statistics computed the way RTSS / MSI Afterburner do, from raw PresentMon frametimes.

    - framerate ("realtime"): frames / time over each completed 1000 ms averaging interval,
      updated once per interval (not a sliding window), like the RTSS OSD value.
    - minimum / maximum: lowest / highest of those per-interval framerate values.
    - average: total frames / total time since the stats were reset (new game process).
    - 0.1% low: percentile method, 1000 / the 99.9th-percentile frametime.
    - frametime: the last frame's present-to-present interval.
    """

    def __init__(self) -> None:
        self.reset(None)

    def reset(self, pid: int | None) -> None:
        self.pid = pid
        self.frames = 0
        self.total_ms = 0.0
        self.bins = [0] * (int(MAX_FRAME_MS / BIN_MS) + 1)
        self.interval_frames = 0
        self.interval_ms = 0.0
        self.framerate: float | None = None
        self.minimum: float | None = None
        self.maximum: float | None = None
        self.last_ms: float | None = None
        self.slice_peak = 0.0
        self.history: deque[float] = deque(maxlen=60)

    def add(self, pid: int, frame_ms: float) -> None:
        if pid != self.pid:
            self.reset(pid)
        if not 0 < frame_ms <= MAX_FRAME_MS:
            return
        self.frames += 1
        self.total_ms += frame_ms
        self.bins[int(frame_ms / BIN_MS)] += 1
        self.last_ms = frame_ms
        self.slice_peak = max(self.slice_peak, frame_ms)
        self.interval_frames += 1
        self.interval_ms += frame_ms
        if self.interval_ms >= AVERAGING_MS:
            fps = self.interval_frames * 1000 / self.interval_ms
            self.framerate = fps
            self.minimum = fps if self.minimum is None else min(self.minimum, fps)
            self.maximum = fps if self.maximum is None else max(self.maximum, fps)
            self.interval_frames = 0
            self.interval_ms = 0.0

    def close_slice(self) -> None:
        """Called every 250 ms: one chart point, the slowest frame in it so stutters stay visible."""
        if self.slice_peak:
            self.history.append(round(self.slice_peak, 2))
        self.slice_peak = 0.0

    def percentile_low(self, fraction: float) -> float | None:
        """FPS at the frametime that only `fraction` of frames exceed (RTSS/Afterburner percentile)."""
        if self.frames < round(1 / fraction):
            return None
        need = max(1, int(self.frames * fraction))
        seen = 0
        for index in range(len(self.bins) - 1, -1, -1):
            seen += self.bins[index]
            if seen >= need:
                return 1000 / ((index + 0.5) * BIN_MS)
        return None

    def snapshot(self) -> dict:
        if not self.frames:
            return {}
        sample = {"average": round(self.frames * 1000 / self.total_ms, 1)}
        if self.framerate is not None:
            sample["realtime"] = round(self.framerate, 1)
            sample["minimum"] = round(self.minimum, 1)
            sample["maximum"] = round(self.maximum, 1)
        if self.last_ms is not None:
            sample["frametime"] = round(self.last_ms, 2)
        low = self.percentile_low(0.001)
        if low is not None:
            sample["low01"] = round(low, 1)
        sample["history"] = list(self.history)
        return sample


def parse_rows(lines, on_frame) -> None:
    """Feed PresentMon CSV lines; call on_frame(app, pid, frame_ms) for each frame row.

    frame_ms is None when the row has no usable frametime (e.g. "NA"), so the frame still counts as activity.
    """
    pid_col = time_col = None
    for row in csv.reader(lines):
        if not row:
            continue
        if row[0] == "Application":
            pid_col = row.index("ProcessID")
            time_col = next((row.index(name) for name in FRAMETIME_COLUMNS if name in row), None)
            continue
        if pid_col is None or time_col is None or len(row) <= max(pid_col, time_col):
            continue
        try:
            pid = int(row[pid_col])
        except ValueError:
            continue
        try:
            frame_ms = float(row[time_col])
        except ValueError:
            frame_ms = None
        on_frame(row[0], pid, frame_ms)


class PresentMonFps:
    def __init__(self, stop: threading.Event, log=None) -> None:
        self.stop = stop
        self.log = log or (lambda message: None)
        self.agent = HttpClient(timeout=1)
        self.stats = FrameStats()
        self.excluded = load_exclusions()
        self.tracker = GameTracker(self.excluded)
        self.lock = threading.Lock()
        self.published = False
        self.process: subprocess.Popen | None = None

    def run(self) -> None:
        exe = find_presentmon()
        if exe is None:
            self.log(".. PhoneBox FPS: PresentMon not found (set PRESENTMON_PATH).")
            return
        warned = False
        while not self.stop.is_set():
            started = time.monotonic()
            code = self._capture(exe)
            if self.stop.is_set():
                break
            if time.monotonic() - started < 5 and not warned:
                warned = True
                message = (f".. PhoneBox FPS: PresentMon exited ({code}). It needs admin rights "
                           "or membership in 'Performance Log Users'.")
                self.log(message)
                log_error(message)
            self.stop.wait(RETRY_SECONDS)
        self._clear()

    def _capture(self, exe: Path) -> int | None:
        command = [str(exe), "--output_stdout", "--no_console_stats", "--no_track_input", "--no_track_gpu",
                   "--session_name", SESSION, "--stop_existing_session"]
        # Drop known non-games inside PresentMon so we parse far fewer rows.
        for name in sorted(self.excluded):
            command += ["--exclude", name]
        try:
            self.process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as error:
            log_error("PresentMon could not start.", error)
            return None
        publisher = threading.Thread(target=self._publish_loop, daemon=True, name="PhoneBox FPS push")
        publisher.start()
        try:
            parse_rows(self.process.stdout, self._on_frame)
        finally:
            code = self.process.wait()
            self.process = None
            self._clear()
        return code

    def _on_frame(self, app: str, pid: int, frame_ms: float | None) -> None:
        with self.lock:
            if self.tracker.frame(app, pid, time.monotonic()) and frame_ms is not None:
                self.stats.add(pid, frame_ms)

    def _publish_loop(self) -> None:
        process = self.process
        tick = 0
        while process is not None and process.poll() is None and not self.stop.is_set():
            self.stop.wait(0.25)
            tick += 1
            foreground_pid, title = foreground_window()
            with self.lock:
                changed = self.tracker.choose(foreground_pid, title, time.monotonic())
                target, game = self.tracker.target, self.tracker.title
                if target is None:
                    if self.stats.pid is not None:
                        self.stats.reset(None)
                    sample = None
                else:
                    if changed:
                        self.stats.reset(target)
                    self.stats.close_slice()
                    sample = self.stats.snapshot() if tick % 4 == 0 else None
            if changed and target is not None:
                self.log(f".. PhoneBox FPS: measuring {game} (pid {target}).")
                try:
                    self.agent.request("POST", GAMING_PAGE)
                except OSError:
                    pass
            if target is None:
                self._clear()
            elif sample:
                try:
                    self.agent.request("POST", f"{FPS_PATH}?ttl=4", body={"game": game, **sample})
                    self.published = True
                except OSError:
                    pass
        if self.stop.is_set() and process is not None and process.poll() is None:
            self.terminate(process)

    def _clear(self) -> None:
        if not self.published:
            return
        self.published = False
        try:
            self.agent.request("DELETE", FPS_PATH)
        except OSError:
            pass  # The 4 s TTL clears it anyway.

    @staticmethod
    def terminate(process: subprocess.Popen) -> None:
        process.terminate()
        try:
            process.wait(3)
        except subprocess.TimeoutExpired:
            process.kill()
        # A killed PresentMon leaves its ETW session open; close it so the next run starts clean.
        exe = find_presentmon()
        if exe:
            try:
                subprocess.run([str(exe), "--session_name", SESSION, "--terminate_existing_session"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.SubprocessError):
                pass


def publish_presentmon_fps(stop: threading.Event, log=None) -> None:
    PresentMonFps(stop, log).run()
