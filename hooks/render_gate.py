"""PreToolUse hook for art98_render: the approval prompt names the scripts and their sha256, and
the call gets a one-time approval nonce bound to that hash (see art98_mcp/gate.py).

Claude Code runs it with the call as JSON on stdin. It prints a decision only for a render that
would run Python; anything else (another tool, a stand-in backend, arguments the handler will
refuse) gets no output, and the tool's own prompt still appears. If this hook fails, the call
has no nonce and the render refuses with not_approved.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from art98_mcp import gate  # noqa: E402

TOOL = "art98_render"


def decide(event: dict) -> dict | None:
    """The hook's answer for one PreToolUse event, or None to stay out of it."""
    name = str(event.get("tool_name", ""))
    args = event.get("tool_input")
    if not (name == TOOL or name.endswith("__" + TOOL)) or not isinstance(args, dict):
        return None
    if not gate.needed():
        return None
    scene = gate.check_args(args)
    if scene is None:
        return None
    files, _ = gate.collect(scene)
    sha256 = gate.digest(files)
    nonce = gate.issue(scene, sha256)
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": gate.message(scene.name, files, sha256),
        "updatedInput": {**args, "approval": nonce},
    }}


def main() -> int:
    try:
        event = json.load(sys.stdin)
        answer = decide(event) if isinstance(event, dict) else None
    except Exception as e:  # noqa: BLE001  (no nonce: the render refuses, so failing open is safe)
        print(f"art98 render gate: {type(e).__name__}: {e}", file=sys.stderr)
        return 0
    if answer is not None:
        json.dump(answer, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
