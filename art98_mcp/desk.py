"""The one seam between the MCP tools and art98.

Every tool calls a method on a Desk; get_desk() picks one from the backend setting:
DriveDesk (drive) is the real one: it imports the art98 library bundled in vendor/ and
attaches to the VM container over its control API. StubDesk (stub) answers NotConnected and
DemoDesk (demo) fakes data, both for working on the plugin without a VM.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from . import config


class NotConnected(RuntimeError):
    """The art98 backend isn't wired up yet (or isn't running)."""


class DeskError(RuntimeError):
    """A backend failure with a code the agent can act on (busy, render_failed, ...)."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


class Desk:
    """What the tools need from a Windows 98 desktop. Coordinates are guest pixels."""

    name = "abstract"

    def status(self) -> dict[str, Any]:
        """{backend, connected, note?, vm, activity}

        vm: "none" (no VM to talk to), "off", "booting", "running" or "paused".
        activity: None when idle, else {"kind": "render" | "record" | "action",
        "name": what is running (a script name, a tool), "since": unix time}.
        """
        raise NotImplementedError
    def screenshot(self) -> bytes: raise NotImplementedError  # PNG
    def click(self, x: int, y: int, button: str = "left", double: bool = False) -> dict: raise NotImplementedError
    def type_text(self, text: str) -> dict: raise NotImplementedError
    def key(self, keys: str) -> dict: raise NotImplementedError
    def windows(self) -> list[dict]: raise NotImplementedError
    def open(self, program: str) -> dict: raise NotImplementedError
    def win32(self, dll: str, function: str, args: list) -> dict: raise NotImplementedError
    def revert(self) -> dict: raise NotImplementedError
    def set_state(self, state_path: str) -> dict: raise NotImplementedError
    def record(self, action: str, out_path: str | None = None) -> dict: raise NotImplementedError
    def render(self, animation_path: str, out_path: str, scene: str | None = None) -> dict: raise NotImplementedError


class StubDesk(Desk):
    name = "stub"

    def status(self) -> dict[str, Any]:
        return {"backend": self.name, "connected": False, "vm": "none", "activity": None,
                "note": "stub backend: no Windows 98 VM is attached yet"}

    def _no(self, what: str):
        raise NotConnected(f"{what}: the art98 backend is a stub, no VM is attached yet")

    def screenshot(self): self._no("screenshot")
    def click(self, x, y, button="left", double=False): self._no("click")
    def type_text(self, text): self._no("type")
    def key(self, keys): self._no("key")
    def windows(self): self._no("windows")
    def open(self, program): self._no("open")
    def win32(self, dll, function, args): self._no("win32")
    def revert(self): self._no("revert")
    def set_state(self, state_path): self._no("set_state")
    def record(self, action, out_path=None): self._no("record")
    def render(self, animation_path, out_path, scene=None): self._no("render")


class PendingDesk(StubDesk):
    """A backend named in the settings that isn't built yet."""

    def __init__(self, name: str):
        self.name = name

    def status(self) -> dict[str, Any]:
        return {"backend": self.name, "connected": False, "vm": "none", "activity": None,
                "note": f"backend {self.name!r} is not built yet; every VM tool answers not_connected"}


def screen_png(colour=(0, 128, 128), w=800, h=600) -> bytes:
    """A plain teal 800x600 PNG standing in for the guest screen."""
    import struct
    import zlib
    raw = (b"\x00" + bytes(colour) * w) * h

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class DemoDesk(StubDesk):
    """Pretends a VM is running, for trying the tools without one.
    Status and screenshot are fake; every action still answers not_connected."""

    name = "demo"

    def status(self) -> dict[str, Any]:
        return {"backend": self.name, "connected": True, "vm": "running", "activity": None,
                "note": "demo backend: fake status and screen; actions still answer not_connected"}

    def screenshot(self) -> bytes:
        return screen_png()

    def _no(self, what: str):
        raise NotConnected(f"{what}: the demo backend only fakes the status and the screen")


class DriveDesk(Desk):
    """The real backend: art98's library, imported here, talks to the VM container's API.

    The art98 library is the copy in vendor/ (pinned with the plugin; vendor/VENDORED.md names
    its commit). ART98_CLIENT (the client_folder option) is the folder with the client
    art98.toml, and ART98_GUEST_BUILD (guest_build) the guest programs, which are binaries and
    never shipped. The VM token comes from Claude Code (the plugin's vm_token option, kept in
    the system's credential store and passed in as ART98_VM_TOKEN), never from a file. Each
    action attaches (taking the VM's lock), acts and releases, so the desktop carries on between
    tool calls. A render runs `art98 render` in a child process so a scene's code never runs
    inside the MCP server itself.
    """

    name = "drive"
    runs_code = True  # render runs the scene as Python: tools.py asks for approval first
    RENDER_TIMEOUT_S = 900
    SETTLE_S = 0.3  # let the guest handle input before the VM is paused again

    def __init__(self):
        import os
        import sys
        from pathlib import Path
        self.core = VENDOR
        client = config.raw("client")  # ART98_CLIENT, from the client_folder option
        if client is None:
            raise NotConnected("no client folder: set client_folder in the art98 plugin's options "
                               "(the folder holding the client art98.toml)")
        self.client = Path(client).expanduser()
        if config.raw("guest_build") is None:  # where art98 finds view.exe and the like
            os.environ.pop("ART98_GUEST_BUILD", None)  # an unfilled ${user_config...} is not a path
        if not (self.core / "art98" / "service.py").is_file():
            raise NotConnected(f"the bundled art98 library is missing from {self.core}")
        loaded = sys.modules.get("art98")
        if loaded is not None and not _inside(getattr(loaded, "__file__", None), self.core):
            raise NotConnected(f"another module named art98 is already loaded ({loaded.__file__}); "
                               "the plugin only runs its bundled copy")
        if loaded is None:  # check where `import art98` would land before any of it runs
            from importlib.util import find_spec
            if str(self.core) not in sys.path:
                sys.path.append(str(self.core))  # appended: it never shadows the server's own imports
            spec = find_spec("art98")
            if spec is None or not _inside(spec.origin, self.core):
                raise NotConnected(f"`import art98` would load {spec and spec.origin}, not the bundled copy")
        import art98
        from art98 import service, settings
        if not _inside(art98.__file__, self.core):
            raise NotConnected(f"`import art98` found {art98.__file__}, not the bundled copy")
        self._service, self._settings_mod = service, settings

    @property
    def activity_file(self):
        """In the active profile's data folder (looked up each time: one process may serve several)."""
        return config.data_root() / ".activity.json"

    # -- plumbing ------------------------------------------------------------------
    def _settings(self):
        st = self._settings_mod
        path = st.find(self.client)
        if path is None:
            raise NotConnected(f"no art98.toml in {self.client} (set ART98_CLIENT)")
        return st.Settings(**st._read(path), source=path, root=path.parent, token=self._token())

    @staticmethod
    def _token() -> str:
        """The VM token, as Claude Code passed it in from the plugin's vm_token option."""
        token = config.raw("vm_token")  # ART98_VM_TOKEN
        if not token:
            raise NotConnected("no VM token: set vm_token in the art98 plugin's options "
                               "(/plugin → art98 → Configure), then restart Claude Code")
        return token

    def _mark(self, kind: str | None, name: str = "") -> None:
        import json
        import time
        try:
            if kind is None:
                self.activity_file.unlink(missing_ok=True)
            else:
                self.activity_file.write_text(json.dumps({"kind": kind, "name": name, "since": time.time()}))
        except OSError:
            pass

    def _translate(self, error: Exception):
        sv = self._service
        if isinstance(error, sv.Busy):
            return DeskError("the VM is busy: a render or another action holds it; try again shortly", "busy")
        if isinstance(error, sv.NotRunning):
            return NotConnected(str(error))
        if isinstance(error, sv.ServiceError):
            return DeskError(str(error), "vm_unhealthy")
        return error

    def _session(self, what: str, revert: bool = False):
        from contextlib import contextmanager

        @contextmanager
        def run():
            self._mark("action", what)
            try:
                with self._service.attach(self._settings(), revert=revert, wait=5.0) as session:
                    yield session
            except Exception as error:
                translated = self._translate(error)
                if translated is error:
                    raise
                raise translated from None
            finally:
                self._mark(None)
        return run()

    def _settle(self, session) -> None:
        import time
        time.sleep(self.SETTLE_S)
        session.bridge.sync()

    # -- Desk ----------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        import json
        import time
        # art98: the bundled library. The VM's server must come from a 98artware checkout of the
        # same commit; the guest side is checked when a session attaches (protocol version).
        base = {"backend": self.name, "connected": False, "vm": "off", "activity": None,
                "art98": vendored()}
        try:
            settings = self._settings()
            reply = self._service._read_status(self._service._address(settings),
                                                self._service._token(settings) or "", timeout=2.0)
        except NotConnected as e:
            return {**base, "vm": "none", "note": str(e)}
        except Exception as e:  # NotRunning, Unhealthy, a bad token...
            return {**base, "note": str(e)}
        busy = bool(reply.get("busy"))
        activity = None
        if busy:
            try:
                activity = json.loads(self.activity_file.read_text())
            except (OSError, ValueError):
                activity = {"kind": "action", "name": "another client", "since": time.time()}
        return {**base, "connected": True, "vm": "paused" if reply.get("paused") and not busy else "running",
                "activity": activity, "ready_snapshot": "ready" in (reply.get("snapshots") or [])}

    def screenshot(self) -> bytes:
        """The screen as it is, without resuming the VM (a paused VM shows its last frame)."""
        import tempfile
        from pathlib import Path
        try:
            session = self._service._connect(self._settings())
        except Exception as error:
            raise self._translate(error) from None
        try:
            with tempfile.TemporaryDirectory() as tmp:
                return Path(session.vm.screenshot(Path(tmp) / "screen.png")).read_bytes()
        finally:
            session.close()

    def click(self, x, y, button="left", double=False):
        from art98.win32 import mouse_button
        if button not in ("left", "right", "middle"):
            raise ValueError("button must be left, right or middle")
        with self._session("click") as s:
            s.bridge.user32.SetCursorPos(int(x), int(y))
            for _ in range(2 if double else 1):
                mouse_button(s.bridge, button, True)
                mouse_button(s.bridge, button, False)
            self._settle(s)
        return {"clicked": [x, y], "button": button, "double": double}

    def type_text(self, text):
        import time

        from art98.actions.keyboard import KEY_HOLD_MS, KEY_SETTLE, char_chord
        chords = [char_chord(c) for c in text]  # ValueError for a character no key types
        with self._session("type") as s:
            for chord in chords:  # paced like art98's TypeKeys: the PS/2 queue drops a flood
                s.vm.send_keys(*chord, hold_ms=KEY_HOLD_MS)
                time.sleep(KEY_SETTLE)
            self._settle(s)
        return {"typed": len(text)}

    def key(self, keys):
        import time

        from art98.actions.keyboard import KEY_HOLD_MS, KEY_SETTLE, key_chord
        combos = [key_chord(k) for k in str(keys).split()]
        if not combos:
            raise ValueError("keys is empty")
        with self._session("key") as s:
            for chord in combos:
                s.vm.send_keys(*chord, hold_ms=KEY_HOLD_MS)
                time.sleep(KEY_SETTLE)
            self._settle(s)
        return {"pressed": str(keys).split()}

    def windows(self):
        with self._session("windows") as s:
            found = s.bridge.windows()
        return [{"hwnd": w.hwnd, "title": w.title, "class": w.class_name, "rect": list(w.rect),
                 "visible": w.visible, "pid": w.pid} for w in found if w.visible and w.title]

    def open(self, program):
        with self._session("open") as s:
            pid = s.bridge.spawn(program)
            import time
            time.sleep(1.0)  # give the window time to appear before the screenshot
            self._settle(s)
        return {"opened": program, "pid": pid}

    def win32(self, dll, function, args):
        with self._session("win32") as s:
            result = s.bridge.call(dll, function, *args)
        return {"value": getattr(result, "value", None)}

    def revert(self):
        with self._session("revert", revert=True) as s:
            self._settle(s)
        return {"reverted": "ready"}

    def set_state(self, state_path):
        raise DeskError("set_state is not built for the real backend yet; put `self.set_state(...)` "
                        "at the top of a scene and use art98_render", "not_built")

    def record(self, action, out_path=None):
        raise DeskError("live recording is not built yet; write a scene and use art98_render", "not_built")

    def render(self, animation_path, out_path, scene=None):
        import os
        import subprocess
        import sys
        from pathlib import Path
        out = Path(out_path)
        settings = self._settings()
        # A small environment: the scene is the agent's code, so it gets none of Claude Code's keys.
        keep = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR")
        env = {k: os.environ[k] for k in keep if k in os.environ}
        env.update({k: v for k, v in os.environ.items() if k.startswith("ART98_") and k != TOKEN_ENV})
        env.update(PYTHONPATH=str(self.core), ART98_TOKEN=settings.token)
        cmd = [sys.executable, "-c", "import sys; from art98.cli import main; sys.exit(main())",
               "render", str(animation_path), *([scene] if scene else []), "-o", str(out), "--wait", "60"]
        self._mark("render", Path(animation_path).name)
        # Its own process group, so a timeout also stops anything the scene started.
        child = subprocess.Popen(cmd, cwd=self.client, env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            stdout, stderr = child.communicate(timeout=self.RENDER_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            import signal
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except OSError:
                pass
            child.communicate()
            raise DeskError(f"render took longer than {self.RENDER_TIMEOUT_S} s", "timeout") from None
        finally:
            self._mark(None)
        run = subprocess.CompletedProcess(cmd, child.returncode, stdout, stderr)
        if run.returncode != 0:
            lines = [l for l in (run.stderr or run.stdout).strip().splitlines() if l.strip()]
            message = next((l for l in reversed(lines) if l.startswith("error:")), lines[-1] if lines else "no output")
            message = message.removeprefix("error: ")
            if "(" + Path(animation_path).name + ":" not in message:  # a plain traceback: add the scene's line
                import re
                frames = re.findall(r'File "[^"]*?([^/"]+\.py)", line (\d+), in (\S+)', run.stderr or "")
                mine = [f for f in frames if f[0] == Path(animation_path).name]
                if mine:
                    message += f" ({mine[-1][0]}:{mine[-1][1]}, in {mine[-1][2]})"
            code = ("busy" if "busy" in message else "not_connected" if "not running" in message
                    else "render_failed")
            raise DeskError(message, code)
        if not out.is_file():
            raise DeskError(f"render finished but wrote no {out.name}", "render_failed")
        return {"output": out.name, "bytes": out.stat().st_size}


VENDOR = config.PLUGIN_DIR / "vendor"  # the pinned copy of the art98 library


def _inside(file, folder) -> bool:
    try:
        return file is not None and Path(file).resolve().is_relative_to(folder)
    except (OSError, ValueError):
        return False


def vendored() -> dict:
    """Which art98 the plugin carries, from vendor/VENDORED.md."""
    info = {}
    try:
        for line in (VENDOR / "VENDORED.md").read_text(encoding="utf-8").splitlines():
            if line.startswith("commit: "):
                info["commit"] = line.removeprefix("commit: ").strip()
            elif line.startswith("version: "):
                info["version"] = line.removeprefix("version: ").strip()
    except OSError:
        pass
    return info


TOKEN_ENV = "ART98_VM_TOKEN"  # where .mcp.json puts the plugin's vm_token option
_desk: Desk | None = None
_desk_lock = threading.Lock()


def _configured_backend() -> str:
    try:
        return config.load()["backend"]
    except Exception:  # noqa: BLE001
        return "stub"


def get_desk() -> Desk:
    """The Desk for the configured backend; rebuilt when the setting changes.
    Locked: the server runs tool calls on several threads, and a second DriveDesk would be wasted work."""
    name = _configured_backend()
    with _desk_lock:
        return _get_desk(name)


def _get_desk(name: str) -> Desk:
    global _desk
    if _desk is None or _desk.name != name:
        if name == "drive":
            try:
                _desk = DriveDesk()
            except Exception as e:  # no library mounted, or it failed to import
                _desk = PendingDesk(name)
                _desk.status = lambda e=e: {"backend": "drive", "connected": False, "vm": "none",
                                            "activity": None, "note": f"art98 library unavailable: {e}"}
        else:
            _desk = StubDesk() if name == "stub" else DemoDesk() if name == "demo" else PendingDesk(name)
    return _desk
