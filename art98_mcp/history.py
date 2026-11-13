"""A log of animation script runs (art98_render), one JSON object per line in history.jsonl
in the plugin's data folder.

Each run: {"t": unix time, "script": "intro.py", "ok": bool, "code": error code or null,
"message": error text, "recording": file in recordings/ when it worked, else null, "ms": float}.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from .config import data_root

_lock = threading.Lock()


def _file() -> Path:
    return data_root() / "history.jsonl"


def append(script: str, ok: bool, code: str | None = None, message: str = "",
           recording: str | None = None, ms: float = 0.0) -> None:
    entry = {"t": time.time(), "script": script, "ok": ok, "code": code,
             "message": (message or "")[:300], "recording": recording if ok else None, "ms": round(ms, 1)}
    try:
        with _lock, _file().open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # history is best-effort; a run never fails because of it


def log_run(script: str, out: Path, ok: bool, code: str | None, message: str, started: float) -> None:
    """One finished render: its recording counts only if it worked and the file exists.
    `started` is time.monotonic() when the run began."""
    append(script, ok, code, message, out.name if ok and out.is_file() else None,
           (time.monotonic() - started) * 1000)


def recent(limit: int = 50) -> list[dict]:
    """The newest runs first. Lines in an older format (no "script") are skipped."""
    try:
        lines = _file().read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and "script" in entry:
            out.append(entry)
            if len(out) >= limit:
                break
    return out
