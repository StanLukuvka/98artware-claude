# Development

How the plugin's folder is laid out, where it keeps what it makes, and how to test and update it.

## The files

```
art98/
├── .claude-plugin/
│   ├── plugin.json      name, version, and the options Claude Code asks for (userConfig)
│   └── marketplace.json this folder as a one-plugin marketplace, for a local install
├── .mcp.json            the MCP server: python3 scripts/server.py, options passed in as ART98_* variables
├── hooks/
│   ├── hooks.json       PreToolUse on art98_render
│   └── render_gate.py   the hook: names the scripts and their sha256, adds a one-time approval
├── scripts/server.py    starts the MCP server
├── art98_mcp/
│   ├── server.py        MCP over stdio (JSON-RPC, no dependencies): initialize, tools/list, tools/call
│   ├── schemas.py       what the model sees for each tool (the Hermes schemas)
│   ├── tools.py         handlers: args → Desk → JSON text, plus a PNG for screenshots
│   ├── gate.py          the render approval: hashing, the snapshot, one-time approval records
│   ├── desk.py          the seam to art98: Desk interface, StubDesk, DemoDesk, DriveDesk (real), get_desk()
│   ├── media.py         the data folders (see below): list, resolve safe names
│   ├── config.py        settings with defaults and checks, read from the options; data_root()
│   ├── combine.py       joins videos with ffmpeg (art98_combine); also a CLI
│   └── history.py       each script run (art98_render) appended to history.jsonl in the data folder
├── skills/
│   ├── art98/           SKILL.md: how the model should use the tools (/art98:art98)
│   ├── status/          /art98:status: VM, scripts, videos and recent renders
│   └── render/          /art98:render <script.py> [Scene]: render one script
├── standalone-skills/art98-install/  SKILL.md: setting up art98 and this plugin (installed on its own)
├── states/              starter desktop state files (.json), copied to the data folder on first use
├── tests/               unittest, with stand-ins; no VM
├── tools/vendor.py      copies the art98 library from a 98artware checkout into vendor/
└── vendor/              the art98 library (art98/), its LICENSE, and VENDORED.md naming its commit
```

What the plugin makes lives outside this folder, in Claude Code's per-plugin data folder
(`${CLAUDE_PLUGIN_DATA}`, `~/.claude/plugins/data/<plugin id>/`), so a plugin update never
touches it:

```
~/.claude/plugins/data/<plugin id>/
├── recordings/          videos (.mp4, .gif)
├── animations/          art98 scene scripts (.py)
├── states/              desktop state files (.json)
├── screenshots/         saved frames (.png)
├── history.jsonl        one line per render
└── .approvals/          one-time render approvals, while a prompt is open
```

Claude Code deletes that folder when the plugin is uninstalled from the last place it is
installed, unless you pass `--keep-data`. Outside Claude Code (tests) the folders fall back to
`ART98_DATA` if set, or to this folder.

## Tests

```bash
python3 -m unittest discover -s tests
```

They use stand-ins (a fake backend that "renders" by recording what it was given) and never
start a VM, Docker or Claude Code. `ruff check .` lints everything but `vendor/`, and
`claude plugin validate --strict .claude-plugin/plugin.json` checks the manifest.

## Updating the bundled art98

```bash
python3 tools/vendor.py /path/to/98artware <commit>
```

It reads the files from git at that commit (never the working tree), so the checkout is only
read. Keep it at the commit the VM runs and, ideally, the one the Hermes plugin carries.

## Not built yet

- `set_state` and `record` on the real backend, once DriveDesk can do them. The Hermes plugin lacks them too.
