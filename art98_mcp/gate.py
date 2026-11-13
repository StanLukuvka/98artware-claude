"""The render approval gate, shared by the PreToolUse hook (hooks/render_gate.py) and
art98_render.

art98_render runs the agent's scene script as Python on this machine. Two things make the user
approve each render that would run code:

1. The MCP server marks art98_render with `_meta["anthropic/requiresUserInteraction"]`, so
   Claude Code prompts on every call, in every permission mode, with no "don't ask again"; in
   modes where nobody can answer (`dontAsk`, `-p`) it refuses the call.
2. The PreToolUse hook names the scripts in that prompt with the sha256 of the scene and the
   animations/ modules it imports, and adds a one-time `approval` nonce to the call's input
   (updatedInput), recorded with that sha256 in the data folder. The handler copies the
   scripts, hashes the copy again and renders only if the nonce is on record for that same hash.

The hook and the server are separate processes, so the record is a small file:
<data>/.approvals/<nonce>.json. Each is used once. A declined call never reaches the server, so
its nonce is never used and lapses (RECORD_TTL_S). A nonce the model writes itself is replaced
by the hook's, and without the hook (hooks off, a failed hook) there is no nonce and the render
refuses.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path

from . import config, media

RECORD_TTL_S = 3600  # a prompt left open longer than this asks again
_NONCE = re.compile(r"[0-9a-f]{32}")
_CODE = {".py", ".pyw", ".pyc", ".pyo", ".so", ".pth"}  # what Python could import or run


def needed() -> bool:
    """True when a render would run Python: the drive backend with allow_render on.
    The stand-in backends run nothing, and with allow_render off the handler refuses."""
    settings = config.load()
    return settings["backend"] == "drive" and settings["allow_render"]


def check_args(args: dict) -> Path | None:
    """The scene a render would run, or None when the handler would refuse the arguments anyway
    (no such scene, a bad output or scene name). Raises nothing."""
    try:
        scene = media.resolve("animations", str(args.get("animation", "")))
        if not scene.is_file():
            return None
        media.resolve("recordings", str(args.get("output", "")))
        if Path(str(args.get("output", ""))).suffix.lower() not in (".mp4", ".gif"):
            return None
        name = args.get("scene") or None
        if name is not None and not str(name).isidentifier():
            return None
        return scene
    except Exception:  # noqa: BLE001  (bad arguments: the handler reports them, and refuses to run)
        return None


def _imported(text: str) -> set[str]:
    """Top-level names a script imports (absolute imports only), read with ast."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module.split(".")[0])
    return names


def _has_python(folder: Path) -> bool:
    """True if the folder holds anything importable, or a symlink (which could lead to some)."""
    return any(p.is_symlink() or p.suffix in _CODE for p in folder.rglob("*"))


def collect(scene: Path) -> tuple[dict[str, str], set[str]]:
    """The scene and every animations/ module or package it imports: {relative path: text}, and
    the package folders among them."""
    src = scene.parent
    files: dict[str, str] = {}
    dirs: set[str] = set()
    todo = [scene.name]
    while todo:
        rel = todo.pop()
        if rel in files:
            continue
        files[rel] = (src / rel).read_text(encoding="utf-8")
        for mod in _imported(files[rel]):
            if (src / f"{mod}.py").is_file():
                todo.append(f"{mod}.py")
            elif (src / mod).is_dir() and mod not in dirs and not mod.startswith("."):
                dirs.add(mod)
                todo.extend(str(p.relative_to(src)) for p in sorted((src / mod).rglob("*.py")))
    return files, dirs


def digest(files: dict[str, str]) -> str:
    """sha256 of the scene and the animations/ modules it imports (the Python that gets copied;
    data files beside it are linked, not hashed)."""
    h = hashlib.sha256()
    for rel in sorted(files):
        for part in (rel, files[rel]):
            data = part.encode("utf-8")
            h.update(len(data).to_bytes(8, "big") + data)
    return h.hexdigest()


@contextlib.contextmanager
def snapshot(scene: Path):
    """Copy the scene and every animations/ module it imports into a fresh folder, so what runs
    is exactly what was approved (a later art98_save_scene can't swap it). Asset and state
    folders and other files beside the scene are linked in, but only ones holding no Python;
    anything with code is either copied (and hashed) or left out. Yields (copy of the scene, files)."""
    src = scene.parent
    files, dirs = collect(scene)
    tmp = Path(tempfile.mkdtemp(prefix=".run-", dir=config.data_root()))
    try:
        for rel, text in files.items():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_text(text, encoding="utf-8")
        for entry in src.iterdir():
            if entry.name in files or entry.name in dirs or entry.name.startswith((".", "__")):
                continue
            if entry.is_dir() and not _has_python(entry):
                (tmp / entry.name).symlink_to(entry, target_is_directory=True)
            elif entry.is_file() and not entry.is_symlink() and entry.suffix not in _CODE:
                (tmp / entry.name).symlink_to(entry)  # images, JSON and the like
        yield tmp / scene.name, files
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _records() -> Path:
    path = config.data_root() / ".approvals"
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def _drop_stale(now: float) -> None:
    for record in _records().glob("*.json"):
        try:
            if now - record.stat().st_mtime > RECORD_TTL_S:
                record.unlink()
        except OSError:
            pass


def issue(scene: Path, sha256: str) -> str:
    """Record a one-time approval nonce for this scene and hash; the hook puts it in the call."""
    now = time.time()
    _drop_stale(now)
    nonce = secrets.token_hex(16)
    path = _records() / f"{nonce}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"scene": str(scene), "sha256": sha256, "t": now}, f)
    return nonce


def take(nonce: object, scene: Path, sha256: str) -> bool:
    """True once for a nonce the hook issued for this exact scene and hash, within RECORD_TTL_S.
    The record is removed whatever the answer, so a nonce never works twice."""
    if not isinstance(nonce, str) or not _NONCE.fullmatch(nonce):
        return False
    path = _records() / f"{nonce}.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()  # only one caller's unlink succeeds
    except (OSError, ValueError):
        return False
    return (isinstance(record, dict) and record.get("scene") == str(scene)
            and record.get("sha256") == sha256
            and time.time() - float(record.get("t", 0)) <= RECORD_TTL_S)


def message(scene_rel: str, files: dict[str, str], sha256: str) -> str:
    """The reason under Claude Code's permission prompt: the risk first, at most 3 file names,
    what an approval covers, and the hash on a row of its own."""
    rels = [scene_rel] + sorted(rel for rel in files if rel != scene_rel)
    shown = ", ".join(f"animations/{rel}" for rel in rels[:3])
    more = f" +{len(rels) - 3} more" if len(rels) > 3 else ""
    return "\n".join([
        "art98_render runs agent-written Python on this machine, with your",
        "file access and the VM token, outside Claude Code's sandbox and checks.",
        f"Files: {shown}{more}",
        "This approval covers this one render of exactly this content;",
        "if the files change before it runs, it refuses.",
        "sha256 of these files:",
        sha256,
    ])
