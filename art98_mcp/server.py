"""The art98 MCP server: the 13 art98 tools over stdio, for Claude Code.

A small MCP server with no dependencies: JSON-RPC 2.0, one message per line on stdin and stdout
(the MCP stdio transport). It answers initialize, ping, tools/list and tools/call; each tool
call runs on its own thread, so a render doesn't hold up art98_status. Logs go to stderr.

    python3 scripts/server.py     (what .mcp.json runs)
"""

from __future__ import annotations

import base64
import json
import sys
import threading
from typing import Any, TextIO

from . import tools
from .desk import vendored

SERVER = {"name": "art98", "version": "0.1.0"}
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # newest first
INSTRUCTIONS = ("Tools for a real Windows 98 SE desktop in a VM, and for rendering art98 scene "
                "scripts to video. Load the art98 skill (art98:art98) before using them.")


def tool_list() -> list[dict]:
    """tools/list entries: the Hermes schemas, with MCP's inputSchema, annotations and _meta."""
    out = []
    for schema, _ in tools.TOOLS:
        name = schema["name"]
        entry: dict[str, Any] = {"name": name, "description": schema["description"],
                                 "inputSchema": schema["parameters"]}
        if name in tools.READ_ONLY:
            entry["annotations"] = {"readOnlyHint": True}
        if name in tools.NEEDS_PERSON:
            entry["_meta"] = {"anthropic/requiresUserInteraction": True}
        out.append(entry)
    return out


HANDLERS = {schema["name"]: handler for schema, handler in tools.TOOLS}


def call(name: str, arguments: Any) -> dict:
    """A tools/call result. Refusals (ok: false) are tool errors the model reads, not protocol errors."""
    handler = HANDLERS.get(name)
    if handler is None:
        return {"content": [{"type": "text", "text": f"unknown tool {name!r}"}], "isError": True}
    result = handler(arguments)
    content: list[dict] = [{"type": "text", "text": result.text}]
    if result.png is not None:
        content.append({"type": "image", "data": base64.b64encode(result.png).decode(),
                        "mimeType": "image/png"})
    return {"content": content, "isError": not result.ok}


class Server:
    def __init__(self, out: TextIO):
        self._out = out
        self._lock = threading.Lock()

    def send(self, message: dict) -> None:
        with self._lock:
            self._out.write(json.dumps(message, ensure_ascii=False) + "\n")
            self._out.flush()

    def reply(self, msg_id: Any, result: dict | None = None, error: dict | None = None) -> None:
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id}
        if error is not None:
            body["error"] = error
        else:
            body["result"] = result if result is not None else {}
        self.send(body)

    def handle(self, message: Any) -> threading.Thread | None:
        """One incoming message. Returns the thread a tool call runs on, if any."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            self.reply(None, error={"code": -32600, "message": "invalid request"})
            return None
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}
        if "id" not in message:  # a notification (initialized, cancelled): nothing to answer
            return None
        if method == "initialize":
            asked = params.get("protocolVersion") if isinstance(params, dict) else None
            version = f"{SERVER['version']}+art98.{vendored().get('commit', 'unknown')[:12]}"
            self.reply(msg_id, {
                "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {**SERVER, "version": version},
                "instructions": INSTRUCTIONS,
            })
        elif method == "ping":
            self.reply(msg_id, {})
        elif method == "tools/list":
            self.reply(msg_id, {"tools": tool_list()})
        elif method == "tools/call":
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                self.reply(msg_id, error={"code": -32602, "message": "tools/call needs a name"})
                return None

            def run() -> None:
                try:
                    self.reply(msg_id, call(params["name"], params.get("arguments")))
                except Exception as e:  # noqa: BLE001  (handlers don't raise; this is the last net)
                    self.reply(msg_id, error={"code": -32603, "message": f"{type(e).__name__}: {e}"})
            thread = threading.Thread(target=run, name=f"art98-{params['name']}", daemon=True)
            thread.start()
            return thread
        else:
            self.reply(msg_id, error={"code": -32601, "message": f"method not found: {method}"})
        return None


def main(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
    server = Server(stdout)
    running: list[threading.Thread] = []
    for line in stdin:
        if not line.strip():
            continue
        try:
            message = json.loads(line)
        except ValueError:
            server.reply(None, error={"code": -32700, "message": "parse error"})
            continue
        thread = server.handle(message)
        if thread is not None:
            running.append(thread)
        running = [t for t in running if t.is_alive()]
    for thread in running:  # stdin closed: let calls in flight answer before exiting
        thread.join()
    return 0
