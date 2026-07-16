from __future__ import annotations

import traceback
from datetime import datetime
from pathlib import Path


ERROR_LOG = Path("build") / "lolrunes-error.log"


def start_error_log_session() -> None:
    ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
    ERROR_LOG.write_text("", encoding="utf-8")


def log_error(message: str, exc: BaseException | None = None) -> None:
    ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"[{stamp}] {message}"]
    if exc is not None:
        lines.append("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).rstrip())
    with ERROR_LOG.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
