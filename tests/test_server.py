"""The MCP server: the protocol over stdio, the tool list, and results with images."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import sys
import unittest

from helpers import PLUGIN, PluginTest

from art98_mcp import schemas, server

HERMES_TOOLS = ["art98_status", "art98_media", "art98_screenshot", "art98_click", "art98_type",
                "art98_key", "art98_windows", "art98_open", "art98_win32", "art98_revert",
                "art98_save_scene", "art98_render", "art98_combine"]


def converse(*messages: dict) -> list[dict]:
    """Run main() over these messages and return every reply."""
    stdin = io.StringIO("".join(json.dumps(m) + "\n" for m in messages))
    stdout = io.StringIO()
    server.main(stdin, stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines()]


def request(msg_id: int, method: str, params: dict | None = None) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id, "method": method, **({"params": params} if params else {})}


class ToolListTest(PluginTest):
    def test_the_server_lists_the_thirteen_tools_the_hermes_plugin_registers(self):
        self.assertEqual([t["name"] for t in server.tool_list()], HERMES_TOOLS)

    def test_each_input_schema_is_the_hermes_schema(self):
        by_name = {getattr(schemas, n)["name"]: getattr(schemas, n) for n in dir(schemas) if n.startswith("ART98_")}
        for tool in server.tool_list():
            expected = json.loads(json.dumps(by_name[tool["name"]]["parameters"]))
            if tool["name"] == "art98_render":  # the one addition: the hook's nonce
                self.assertIn("approval", expected["properties"])
                expected["properties"].pop("approval")
                got = json.loads(json.dumps(tool["inputSchema"]))
                got["properties"].pop("approval")
                self.assertEqual(got, expected)
            else:
                self.assertEqual(tool["inputSchema"], expected)

    def test_only_render_requires_a_person_to_approve_every_call(self):
        flagged = [t["name"] for t in server.tool_list()
                   if (t.get("_meta") or {}).get("anthropic/requiresUserInteraction") is True]
        self.assertEqual(flagged, ["art98_render"])

    def test_only_tools_that_take_no_vm_lock_are_marked_read_only(self):
        read_only = [t["name"] for t in server.tool_list() if (t.get("annotations") or {}).get("readOnlyHint")]
        self.assertEqual(read_only, ["art98_status", "art98_media"])


class ProtocolTest(PluginTest):
    def test_initialize_echoes_a_known_protocol_version_and_offers_tools(self):
        reply, = converse(request(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                    "clientInfo": {"name": "test", "version": "0"}}))
        self.assertEqual(reply["id"], 1)
        self.assertEqual(reply["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", reply["result"]["capabilities"])
        self.assertEqual(reply["result"]["serverInfo"]["name"], "art98")

    def test_an_unknown_protocol_version_gets_the_newest_the_server_knows(self):
        reply, = converse(request(1, "initialize", {"protocolVersion": "1999-01-01"}))
        self.assertEqual(reply["result"]["protocolVersion"], server.PROTOCOLS[0])

    def test_notifications_get_no_reply(self):
        replies = converse({"jsonrpc": "2.0", "method": "notifications/initialized"}, request(2, "ping"))
        self.assertEqual(replies, [{"jsonrpc": "2.0", "id": 2, "result": {}}])

    def test_an_unknown_method_is_a_method_not_found_error(self):
        reply, = converse(request(3, "resources/list"))
        self.assertEqual(reply["error"]["code"], -32601)

    def test_a_line_that_is_not_json_is_a_parse_error(self):
        stdout = io.StringIO()
        server.main(io.StringIO("{nope\n"), stdout)
        self.assertEqual(json.loads(stdout.getvalue())["error"]["code"], -32700)

    def test_a_refusal_is_a_tool_error_the_model_reads(self):
        reply, = converse(request(4, "tools/call", {"name": "art98_click", "arguments": {"x": 1, "y": 2}}))
        result = reply["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(json.loads(result["content"][0]["text"])["code"], "not_connected")

    def test_an_unknown_tool_is_a_tool_error(self):
        reply, = converse(request(5, "tools/call", {"name": "art98_nope", "arguments": {}}))
        self.assertTrue(reply["result"]["isError"])

    def test_status_on_the_stub_answers_and_shows_no_secret(self):
        os.environ["ART98_VM_TOKEN"] = "secret-token-value"
        reply, = converse(request(6, "tools/call", {"name": "art98_status", "arguments": {}}))
        text = reply["result"]["content"][0]["text"]
        self.assertFalse(reply["result"]["isError"])
        self.assertEqual(json.loads(text)["backend"], "stub")
        self.assertNotIn("secret-token-value", text)


class DemoScreenshotTest(PluginTest):
    settings = {"ART98_BACKEND": "demo"}

    def test_a_screenshot_comes_back_as_an_mcp_image_block(self):
        reply, = converse(request(7, "tools/call", {"name": "art98_screenshot", "arguments": {"save": True}}))
        text, image = reply["result"]["content"]
        self.assertEqual(text["type"], "text")
        self.assertEqual(image["type"], "image")
        self.assertEqual(image["mimeType"], "image/png")
        self.assertTrue(base64.b64decode(image["data"]).startswith(b"\x89PNG"))
        self.assertEqual(len(list((self.data / "screenshots").glob("shot-*.png"))), 1)


class StdioProcessTest(PluginTest):
    def test_the_launcher_speaks_mcp_over_stdin_and_stdout(self):
        messages = [request(1, "initialize", {"protocolVersion": "2025-06-18"}),
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    request(2, "tools/list"),
                    request(3, "tools/call", {"name": "art98_media", "arguments": {"kind": "states"}})]
        run = subprocess.run([sys.executable, "-I", str(PLUGIN / "scripts" / "server.py")],
                             input="".join(json.dumps(m) + "\n" for m in messages),
                             capture_output=True, text=True, timeout=30,
                             env={"PATH": os.environ.get("PATH", ""), "ART98_DATA": str(self.data),
                                  "ART98_BACKEND": "${user_config.backend}"})
        self.assertEqual(run.returncode, 0, run.stderr)
        replies = {r["id"]: r for r in map(json.loads, run.stdout.splitlines())}
        self.assertEqual(len(replies[2]["result"]["tools"]), 13)
        media = json.loads(replies[3]["result"]["content"][0]["text"])
        self.assertEqual([f["name"] for f in media["files"]], ["clean.json"])  # the starter state
        # the version names the vendored art98 commit
        self.assertTrue(re.fullmatch(r"0\.1\.0\+art98\.[0-9a-f]{12}", replies[1]["result"]["serverInfo"]["version"]))


if __name__ == "__main__":
    unittest.main()
