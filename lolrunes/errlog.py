from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path


LOG_NAME = "lolrunes-error.log"


def _log_dirs() -> list[Path]:
    # Never rely on the working directory: Startup/autostart launches run from System32.
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
    dirs = [base / "build"]
    if os.environ.get("LOCALAPPDATA"):
        dirs.append(Path(os.environ["LOCALAPPDATA"]) / "lolrunes")
    return dirs


def _resolve_log() -> Path | None:
    for folder in _log_dirs():
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / LOG_NAME
            with path.open("a", encoding="utf-8"):
                pass
            return path
        except OSError:
            continue
    return None


ERROR_LOG = _resolve_log()


def start_error_log_session() -> None:
    if ERROR_LOG is None:
        return
    try:
        ERROR_LOG.write_text("", encoding="utf-8")
    except OSError:
        pass


def log_error(message: str, exc: BaseException | None = None) -> None:
    if ERROR_LOG is None:
        return
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"[{stamp}] {message}"]
    if exc is not None:
        lines.append("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).rstrip())
    try:
        with ERROR_LOG.open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError:
        pass  # Logging must never take the app down.
