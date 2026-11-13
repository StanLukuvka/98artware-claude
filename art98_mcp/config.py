"""Plugin settings and the data folder. Defaults and checks live here; plugin.json's userConfig
declares the same keys.

The user sets the values in Claude Code (the plugin's options, asked for when it is enabled, or
`/plugin` → art98 → Configure). Claude Code passes them on as environment variables: .mcp.json
maps each `${user_config.<key>}` to `ART98_<KEY>` for the MCP server, and hooks get
`CLAUDE_PLUGIN_OPTION_<KEY>`. Nothing here writes settings: the model can't change them.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

PLUGIN_ID = "art98"
PLUGIN_DIR = Path(__file__).resolve().parents[1]

# name: (default, kind, rule). kind is the Python type; rule is a tuple of choices or (min, max).
FIELDS: dict[str, tuple[Any, type, Any]] = {
    "backend": ("stub", str, ("stub", "demo", "drive")),  # which Desk the tools use; demo = fake data
    "screenshot_after": (True, bool, None),             # default for the action tools
    "allow_win32": (False, bool, None),                 # art98_win32 refuses unless on
    "allow_render": (False, bool, None),                # art98_render (runs scene Python) refuses unless on
    "record_fps": (30, int, (1, 60)),                   # frame rate art98_combine writes
}


class ConfigError(ValueError):
    pass


def data_root() -> Path:
    """Where the plugin keeps its files: ART98_DATA if set, else Claude Code's per-plugin data
    folder (CLAUDE_PLUGIN_DATA, kept across plugin updates), else beside the code (tests)."""
    root = Path(_env("ART98_DATA") or _env("CLAUDE_PLUGIN_DATA") or PLUGIN_DIR).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _env(name: str) -> str | None:
    """An environment value, or None when it is empty or an unfilled `${user_config.x}`."""
    value = os.environ.get(name, "").strip()
    return None if not value or value.startswith("${") else value


def raw(name: str) -> str | None:
    """A setting as Claude Code passed it: ART98_<NAME> (MCP server), else
    CLAUDE_PLUGIN_OPTION_<NAME> (hooks)."""
    return _env(f"ART98_{name.upper()}") or _env(f"CLAUDE_PLUGIN_OPTION_{name.upper()}")


def defaults() -> dict[str, Any]:
    return {name: spec[0] for name, spec in FIELDS.items()}


def load() -> dict[str, Any]:
    """Given values over the defaults; a value that fails its check is ignored."""
    values = defaults()
    for name in FIELDS:
        text = raw(name)
        if text is None:
            continue
        try:
            values[name] = _check(name, _parse(name, text))
        except ConfigError:
            pass
    return values


def _parse(name: str, text: str) -> Any:
    kind = FIELDS[name][1]
    if kind is bool:
        if text.lower() in ("true", "1", "yes", "on"):
            return True
        if text.lower() in ("false", "0", "no", "off"):
            return False
        raise ConfigError(f"{name} must be true or false")
    if kind is int:
        try:
            return int(float(text))
        except ValueError:
            raise ConfigError(f"{name} must be a number") from None
    return text


def _check(name: str, value: Any) -> Any:
    if name not in FIELDS:
        raise ConfigError(f"unknown setting {name!r}")
    _, kind, rule = FIELDS[name]
    if kind is int and isinstance(value, bool) or not isinstance(value, kind):
        raise ConfigError(f"{name} must be {kind.__name__}")
    if isinstance(rule, tuple) and kind is str and value not in rule:
        raise ConfigError(f"{name} must be one of {', '.join(rule)}")
    if isinstance(rule, tuple) and kind is int and not rule[0] <= value <= rule[1]:
        raise ConfigError(f"{name} must be between {rule[0]} and {rule[1]}")
    return value
