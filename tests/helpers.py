"""Stand-ins for the tests: a temporary data folder and settings, and a Desk that pretends to run
code. No test talks to a VM, Docker or Claude Code."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN))

from art98_mcp import desk as desk_module  # noqa: E402
from art98_mcp.desk import Desk, screen_png  # noqa: E402

# Settings variables the tests own: cleared first so the developer's shell can't leak in.
SETTING_VARS = [k for k in os.environ if k.startswith(("ART98_", "CLAUDE_PLUGIN_"))]


class FakeDriveDesk(Desk):
    """Pretends to be the real backend: runs_code like DriveDesk, records each render."""

    name = "drive"
    runs_code = True

    def __init__(self):
        self.renders: list[tuple[str, str, str | None, str]] = []

    def status(self):
        return {"backend": self.name, "connected": True, "vm": "paused", "activity": None}

    def screenshot(self):
        return screen_png((0, 0, 0), 8, 6)

    def click(self, x, y, button="left", double=False):
        return {"clicked": [x, y], "button": button, "double": double}

    def render(self, animation_path, out_path, scene=None):
        source = Path(animation_path).read_text(encoding="utf-8")
        self.renders.append((animation_path, out_path, scene, source))
        Path(out_path).write_bytes(b"video")
        return {"output": Path(out_path).name, "bytes": 5}


class PluginTest(unittest.TestCase):
    """Each test gets its own data folder and default settings; the Desk is rebuilt."""

    settings: dict[str, str] = {}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = Path(self._tmp.name)
        env = {"ART98_DATA": str(self.data), **self.settings}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        for name in SETTING_VARS:
            if name not in env:
                os.environ.pop(name, None)
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)
        desk_module._desk = None
        self.addCleanup(setattr, desk_module, "_desk", None)

    def use_fake_drive(self) -> FakeDriveDesk:
        fake = FakeDriveDesk()
        patcher = mock.patch("art98_mcp.tools.get_desk", return_value=fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def write_scene(self, name: str, source: str) -> Path:
        path = self.data / "animations" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path


SCENE = """from art98.anim import *


class Hello(Scene):
    def construct(self):
        self.pause(1)
"""
