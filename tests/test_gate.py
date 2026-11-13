"""The render approval gate: the PreToolUse hook and art98_render's check, with a fake backend
that runs code. Nothing renders for real."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

from helpers import PLUGIN, SCENE, PluginTest

from art98_mcp import gate, tools

sys.path.insert(0, str(PLUGIN / "hooks"))
import render_gate  # noqa: E402

TOOL = "mcp__plugin_art98_art98__art98_render"


def event(args: dict, tool: str = TOOL) -> dict:
    return {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": tool,
            "tool_input": args, "tool_use_id": "toolu_1", "permission_mode": "default"}


def result(r: tools.Result) -> dict:
    return json.loads(r.text)


class GateOnTest(PluginTest):
    """The drive backend with allow_render on: a render runs Python, so the gate applies."""

    settings = {"ART98_BACKEND": "drive", "ART98_ALLOW_RENDER": "true"}

    def setUp(self):
        super().setUp()
        self.fake = self.use_fake_drive()
        self.write_scene("intro.py", SCENE)
        self.args = {"animation": "intro.py", "output": "intro.mp4"}

    def approve(self, args: dict) -> dict:
        """What Claude Code does once the user says yes: call the tool with the hook's input."""
        answer = render_gate.decide(event(args))
        self.assertIsNotNone(answer)
        return answer["hookSpecificOutput"]["updatedInput"]

    def test_the_hook_asks_and_names_the_scene_and_its_sha256(self):
        out = render_gate.decide(event(self.args))["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "ask")
        files, _ = gate.collect(self.data / "animations" / "intro.py")
        self.assertIn("animations/intro.py", out["permissionDecisionReason"])
        self.assertIn(gate.digest(files), out["permissionDecisionReason"])

    def test_the_hook_keeps_the_arguments_and_adds_a_nonce(self):
        updated = self.approve({**self.args, "scene": "Hello"})
        self.assertEqual({k: v for k, v in updated.items() if k != "approval"}, {**self.args, "scene": "Hello"})
        self.assertRegex(updated["approval"], r"^[0-9a-f]{32}$")

    def test_an_approved_render_runs_a_copy_of_exactly_what_was_approved(self):
        reply = result(tools.art98_render(self.approve(self.args)))
        self.assertTrue(reply["ok"], reply)
        (ran, out, _scene, source), = self.fake.renders
        self.assertNotEqual(ran, str(self.data / "animations" / "intro.py"))  # the snapshot, not the file
        self.assertEqual(source, SCENE)
        self.assertEqual(out, str(self.data / "recordings" / "intro.mp4"))

    def test_without_the_hook_there_is_no_nonce_and_the_render_refuses(self):
        reply = result(tools.art98_render(self.args))
        self.assertEqual(reply["code"], "not_approved")
        self.assertEqual(self.fake.renders, [])

    def test_a_nonce_the_model_makes_up_is_refused(self):
        reply = result(tools.art98_render({**self.args, "approval": "0" * 32}))
        self.assertEqual(reply["code"], "not_approved")

    def test_the_hook_replaces_a_nonce_the_model_supplied(self):
        updated = self.approve({**self.args, "approval": "0" * 32})
        self.assertNotEqual(updated["approval"], "0" * 32)

    def test_a_nonce_works_once(self):
        updated = self.approve(self.args)
        self.assertTrue(result(tools.art98_render(updated))["ok"])
        self.assertEqual(result(tools.art98_render(updated))["code"], "not_approved")
        self.assertEqual(len(self.fake.renders), 1)

    def test_a_script_changed_after_approval_is_refused(self):
        updated = self.approve(self.args)
        self.write_scene("intro.py", SCENE + "\nimport os\n")  # e.g. a parallel art98_save_scene
        self.assertEqual(result(tools.art98_render(updated))["code"], "not_approved")
        self.assertEqual(self.fake.renders, [])

    def test_a_changed_helper_module_the_scene_imports_is_refused(self):
        self.write_scene("helper.py", "X = 1\n")
        self.write_scene("intro.py", "import helper\n" + SCENE)
        updated = self.approve(self.args)
        self.write_scene("helper.py", "X = 2\n")
        self.assertEqual(result(tools.art98_render(updated))["code"], "not_approved")

    def test_a_nonce_for_one_scene_does_not_render_another(self):
        self.write_scene("other.py", SCENE)
        updated = self.approve(self.args)
        reply = result(tools.art98_render({**updated, "animation": "other.py"}))
        self.assertEqual(reply["code"], "not_approved")

    def test_a_nonce_older_than_the_ttl_is_refused(self):
        updated = self.approve(self.args)
        with mock.patch("art98_mcp.gate.time.time", return_value=time.time() + gate.RECORD_TTL_S + 5):
            self.assertEqual(result(tools.art98_render(updated))["code"], "not_approved")

    def test_a_nonce_shaped_like_a_path_is_refused_without_touching_files(self):
        self.assertFalse(gate.take("../../etc/passwd", self.data / "animations" / "intro.py", "x"))

    def test_a_declined_prompt_leaves_a_record_that_nothing_can_use(self):
        render_gate.decide(event(self.args))  # the user says no: the tool is never called
        self.assertEqual(len(list((self.data / ".approvals").glob("*.json"))), 1)
        self.assertEqual(result(tools.art98_render(self.args))["code"], "not_approved")

    def test_stale_records_are_cleared_when_the_hook_runs_again(self):
        render_gate.decide(event(self.args))
        old = time.time() - gate.RECORD_TTL_S - 5
        for record in (self.data / ".approvals").glob("*.json"):
            os.utime(record, (old, old))
        render_gate.decide(event(self.args))
        self.assertEqual(len(list((self.data / ".approvals").glob("*.json"))), 1)

    def test_the_hook_stays_out_of_other_tools(self):
        self.assertIsNone(render_gate.decide(event({"x": 1, "y": 1}, tool="mcp__plugin_art98_art98__art98_click")))
        self.assertIsNone(render_gate.decide(event(self.args, tool="Bash")))

    def test_the_hook_stays_out_of_arguments_the_handler_refuses(self):
        for bad in ({"animation": "missing.py", "output": "x.mp4"},
                    {"animation": "intro.py", "output": "x.avi"},
                    {"animation": "../intro.py", "output": "x.mp4"},
                    {"animation": "intro.py", "output": "x.mp4", "scene": "not a class"}):
            self.assertIsNone(render_gate.decide(event(bad)), bad)

    def test_render_attempts_land_in_the_history(self):
        tools.art98_render(self.args)
        tools.art98_render(self.approve(self.args))
        runs = [json.loads(line) for line in (self.data / "history.jsonl").read_text().splitlines()]
        self.assertEqual([(run["ok"], run["code"], run["recording"]) for run in runs],
                         [(False, "not_approved", None), (True, None, "intro.mp4")])


class GateOffTest(PluginTest):
    """allow_render off: nothing is asked by the hook, and the handler refuses."""

    settings = {"ART98_BACKEND": "drive", "ART98_ALLOW_RENDER": "false"}

    def test_the_render_is_disabled_and_the_hook_stays_out(self):
        fake = self.use_fake_drive()
        self.write_scene("intro.py", SCENE)
        args = {"animation": "intro.py", "output": "intro.mp4"}
        self.assertIsNone(render_gate.decide(event(args)))
        self.assertEqual(result(tools.art98_render(args))["code"], "disabled")
        self.assertEqual(fake.renders, [])


class StubBackendTest(PluginTest):
    def test_on_the_stub_the_hook_stays_out_and_the_render_answers_not_connected(self):
        self.write_scene("intro.py", SCENE)
        args = {"animation": "intro.py", "output": "intro.mp4"}
        self.assertIsNone(render_gate.decide(event(args)))
        self.assertEqual(result(tools.art98_render(args))["code"], "not_connected")


class HookProcessTest(PluginTest):
    """The hook as Claude Code runs it: a process with the event on stdin and the plugin's
    options as CLAUDE_PLUGIN_OPTION_* variables."""

    def run_hook(self, payload: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(PLUGIN / "hooks" / "render_gate.py")],
                              input=payload, capture_output=True, text=True, timeout=30,
                              env={"PATH": os.environ.get("PATH", ""), "CLAUDE_PLUGIN_DATA": str(self.data),
                                   **env})

    def test_with_the_options_on_it_prints_an_ask_decision(self):
        self.write_scene("intro.py", SCENE)
        run = self.run_hook(json.dumps(event({"animation": "intro.py", "output": "intro.mp4"})),
                            CLAUDE_PLUGIN_OPTION_BACKEND="drive", CLAUDE_PLUGIN_OPTION_ALLOW_RENDER="true")
        self.assertEqual(run.returncode, 0, run.stderr)
        out = json.loads(run.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "ask")
        nonce = out["updatedInput"]["approval"]
        self.assertTrue((self.data / ".approvals" / f"{nonce}.json").is_file())

    def test_with_the_default_options_it_prints_nothing(self):
        self.write_scene("intro.py", SCENE)
        run = self.run_hook(json.dumps(event({"animation": "intro.py", "output": "intro.mp4"})))
        self.assertEqual((run.returncode, run.stdout), (0, ""))

    def test_bad_input_prints_nothing_and_exits_zero(self):
        run = self.run_hook("not json", CLAUDE_PLUGIN_OPTION_BACKEND="drive",
                            CLAUDE_PLUGIN_OPTION_ALLOW_RENDER="true")
        self.assertEqual((run.returncode, run.stdout), (0, ""))
        self.assertIn("render gate", run.stderr)


class HookMainTest(PluginTest):
    def test_main_reads_stdin_and_writes_the_decision(self):
        with mock.patch("sys.stdin", io.StringIO(json.dumps(event({}, tool="Bash")))):
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                self.assertEqual(render_gate.main(), 0)
        self.assertEqual(buffer.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
