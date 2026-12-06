from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable

from .http import HttpClient
from .opgg_build import fetch_build


AGENT = "http://127.0.0.1:8765"
BUILD_PATH = f"{AGENT}/api/push/lol-build-card"


class BuildPublisher:
    def __init__(self, log: Callable[[str], None]) -> None:
        self.log = log
        self.pending: queue.Queue[tuple[int, dict | None]] = queue.Queue()
        self.revision = 0
        self.cache: dict[str, tuple[float, dict]] = {}
        self.agent = HttpClient(timeout=2)
        threading.Thread(target=self._run, daemon=True, name="PhoneBox build").start()

    def submit(self, selection: dict | None) -> None:
        self.revision += 1
        self.pending.put((self.revision, selection))

    def _run(self) -> None:
        while True:
            revision, selection = self.pending.get()
            if revision != self.revision:
                continue
            try:
                if selection is None:
                    self.agent.request("DELETE", BUILD_PATH)
                else:
                    self._publish(revision, selection)
            except OSError as error:
                self.log(f".. PhoneBox build delivery failed: {error}")

    def _publish(self, revision: int, selection: dict) -> None:
        url = selection.get("url")
        delivery = f"{BUILD_PATH}?ttl=10800"
        response = self.agent.request("POST", delivery, body={**selection, "status": "loading" if url else "unavailable"})
        if not 200 <= response.status < 300:
            self.log(f".. PhoneBox declined the build (HTTP {response.status}).")
            return
        if revision != self.revision:
            return
        self.agent.request("POST", f"{AGENT}/api/goto/gaming?countdown=0")
        if not url:
            return
        expires, sections = self.cache.get(url, (0, {}))
        if expires <= time.monotonic():
            try:
                sections = fetch_build(url)
            except OSError:
                sections = {}
            if sections:
                if len(self.cache) >= 64:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[url] = (time.monotonic() + 3600, sections)
        if revision == self.revision:
            self.agent.request("POST", delivery, body={**selection, "status": "ready" if sections else "unavailable", "sections": sections})
