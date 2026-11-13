"""Tool handlers, settings, the Desk choice and the plugin's config files, without a VM."""

from __future__ import annotations

import json
import os
import re
import unittest

from helpers import PLUGIN, SCENE, PluginTest

from art98_mcp import config, desk, media, tools


def result(r: tools.Result) -> dict:
    return json.loads(r.text)


class SaveSceneTest(PluginTest):
    def test_a_valid_scene_is_saved_and_its_classes_listed(self):
        reply = result(tools.art98_save_scene({"name": "intro.py", "source": SCENE}))
        self.assertEqual((reply["ok"], reply["scenes"]), (True, ["Hello"]))
        self.assertEqual((self.data / "animations" / "intro.py").read_text(), SCENE)

    def test_a_syntax_error_is_refused_with_its_line(self):
        reply = result(tools.art98_save_scene({"name": "bad.py", "source": "x = (\n"}))
        self.assertEqual(reply["code"], "syntax_error")
        self.assertEqual(reply["line"], 1)
        self.assertFalse((self.data / "animations" / "bad.py").exists())

    def test_an_existing_script_needs_overwrite(self):
        tools.art98_save_scene({"name": "intro.py", "source": SCENE})
        self.assertEqual(result(tools.art98_save_scene({"name": "intro.py", "source": SCENE}))["code"], "exists")
        again = tools.art98_save_scene({"name": "intro.py", "source": SCENE, "overwrite": True})
        self.assertTrue(result(again)["replaced"])

    def test_a_path_in_the_name_is_refused(self):
        for name in ("../x.py", "sub/x.py", ".hidden.py", "a\nb.py"):
            self.assertEqual(result(tools.art98_save_scene({"name": name, "source": SCENE}))["code"],
                             "bad_arguments", name)

    def test_a_helper_with_no_class_is_saved_with_a_note(self):
        reply = result(tools.art98_save_scene({"name": "helper.py", "source": "X = 1\n"}))
        self.assertIn("helper", reply["note"])


class HandlerTest(PluginTest):
    def test_arguments_that_are_not_an_object_are_refused(self):
        self.assertEqual(result(tools.art98_media(["recordings"]))["code"], "bad_arguments")

    def test_an_unknown_media_kind_is_bad_arguments(self):
        self.assertEqual(result(tools.art98_media({"kind": "secrets"}))["code"], "bad_arguments")

    def test_win32_is_off_by_default(self):
        self.assertEqual(result(tools.art98_win32({"dll": "user32", "function": "GetDesktopWindow"}))["code"],
                         "disabled")

    def test_combine_checks_its_inputs_before_running_ffmpeg(self):
        self.assertEqual(result(tools.art98_combine({"recordings": ["a.mp4"], "output": "x.mp4"}))["code"],
                         "bad_arguments")
        self.assertEqual(result(tools.art98_combine({"recordings": ["a.mp4", "b.mp4"], "output": "x.mp4"}))["code"],
                         "not_found")

    def test_an_action_returns_a_screenshot_unless_asked_not_to(self):
        self.use_fake_drive()
        with_shot = tools.art98_click({"x": 5, "y": 6})
        self.assertIsNotNone(with_shot.png)
        without = tools.art98_click({"x": 5, "y": 6, "screenshot_after": False})
        self.assertIsNone(without.png)
        self.assertEqual(result(without)["clicked"], [5, 6])


class ScreenshotAfterOffTest(PluginTest):
    settings = {"ART98_SCREENSHOT_AFTER": "false"}

    def test_the_option_sets_the_default(self):
        self.use_fake_drive()
        self.assertIsNone(tools.art98_click({"x": 1, "y": 1}).png)


class ConfigTest(PluginTest):
    def test_defaults_when_nothing_is_set(self):
        self.assertEqual(config.load(), config.defaults())

    def test_values_come_from_the_server_variables_and_the_hook_variables(self):
        os.environ["ART98_BACKEND"] = "demo"
        os.environ["CLAUDE_PLUGIN_OPTION_ALLOW_RENDER"] = "true"
        os.environ["ART98_RECORD_FPS"] = "24"
        self.assertEqual(config.load()["backend"], "demo")
        self.assertIs(config.load()["allow_render"], True)
        self.assertEqual(config.load()["record_fps"], 24)

    def test_an_unfilled_user_config_reference_counts_as_unset(self):
        os.environ["ART98_BACKEND"] = "${user_config.backend}"
        os.environ["ART98_VM_TOKEN"] = "${user_config.vm_token}"
        self.assertEqual(config.load()["backend"], "stub")
        self.assertIsNone(config.raw("vm_token"))

    def test_a_value_outside_its_range_is_ignored(self):
        os.environ["ART98_BACKEND"] = "real"
        os.environ["ART98_RECORD_FPS"] = "120"
        self.assertEqual((config.load()["backend"], config.load()["record_fps"]), ("stub", 30))

    def test_the_data_folder_falls_back_to_claude_codes_plugin_data(self):
        os.environ.pop("ART98_DATA")
        os.environ["CLAUDE_PLUGIN_DATA"] = str(self.data / "cc")
        self.assertEqual(media.folder("recordings"), self.data / "cc" / "recordings")


class DriveSetupTest(PluginTest):
    settings = {"ART98_BACKEND": "drive"}

    def test_without_a_client_folder_drive_reports_what_to_set(self):
        status = desk.get_desk().status()
        self.assertEqual((status["backend"], status["connected"]), ("drive", False))
        self.assertIn("client_folder", status["note"])

    def test_without_a_token_drive_reports_what_to_set(self):
        os.environ["ART98_CLIENT"] = str(self.data)
        (self.data / "art98.toml").write_text('[vm]\ntransport = "tcp"\n')
        status = desk.get_desk().status()
        self.assertFalse(status["connected"])
        self.assertIn("vm_token", status["note"])
        self.assertTrue(re.fullmatch(r"[0-9a-f]{40}", status["art98"]["commit"]))


class PluginFilesTest(unittest.TestCase):
    """The manifest, .mcp.json and hooks.json agree with the code."""

    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        cls.mcp = json.loads((PLUGIN / ".mcp.json").read_text())
        cls.hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())

    def test_every_setting_is_a_user_option_with_the_same_default(self):
        options = self.manifest["userConfig"]
        for name, (default, _, _) in config.FIELDS.items():
            self.assertEqual(options[name]["default"], default, name)
        self.assertEqual(options["backend"]["options"], list(config.FIELDS["backend"][2]))

    def test_every_user_option_reaches_the_server(self):
        env = self.mcp["mcpServers"]["art98"]["env"]
        given = {re.fullmatch(r"\$\{user_config\.(\w+)\}", v).group(1) for v in env.values()}
        self.assertEqual(given, set(self.manifest["userConfig"]))
        for name in config.FIELDS:
            self.assertEqual(env[f"ART98_{name.upper()}"], f"${{user_config.{name}}}")

    def test_only_the_token_is_sensitive(self):
        sensitive = [k for k, v in self.manifest["userConfig"].items() if v.get("sensitive")]
        self.assertEqual(sensitive, ["vm_token"])

    def test_the_hook_matches_the_render_tools_full_name(self):
        entry, = self.hooks["hooks"]["PreToolUse"]
        plugin, server = self.manifest["name"], next(iter(self.mcp["mcpServers"]))
        self.assertEqual(entry["matcher"], f"mcp__plugin_{plugin}_{server}__art98_render")
        self.assertEqual(entry["hooks"][0]["args"], ["${CLAUDE_PLUGIN_ROOT}/hooks/render_gate.py"])


if __name__ == "__main__":
    unittest.main()
