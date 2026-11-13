# art98 plugin for Claude Code

Lets Claude Code drive a real Windows 98 SE VM through art98. The `drive` backend talks to the
art98 VM container; `stub` and `demo` work without one. It is the Claude Code twin of the
[Hermes plugin](https://github.com/StanLukuvka/98artware-hermes): the same 13 tools with the same
schemas, the same backends and the same art98 library, with Claude Code's own pieces where
Hermes has its own.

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

## Settings

The plugin's options (`userConfig` in `plugin.json`). Claude Code asks for them when the plugin
is enabled; change them later under `/plugin` → art98 → Configure (non-secret ones also show in
`/config`). Restart Claude Code after a change: the MCP server reads them when it starts.

| Option | Default | What |
| --- | --- | --- |
| `backend` | `stub` | `drive` is the real VM; `stub` and `demo` are stand-ins |
| `screenshot_after` | on | Whether actions return a screenshot when the agent doesn't say |
| `allow_win32` | off | Lets the agent call Win32 functions in the guest (`art98_win32`) |
| `allow_render` | off | Lets the agent render its scene scripts (`art98_render`); see below |
| `record_fps` | 30 | Frame rate `art98_combine` writes, 1 to 60 |
| `client_folder` | | The folder with the client `art98.toml` (drive only) |
| `guest_build` | | `98artware/guest/build`, the guest programs such as `view.exe` |
| `vm_token` | | The VM's token, kept in the system's credential store (drive only) |

The model can read the non-secret settings (`art98_status` shows them) but has no tool to change
them.

### Demo backend

`demo` reports a running VM and a plain teal screen, so the tools can be tried without one.
Actions still answer `not_connected` under `demo`.

## Requirements and behaviour

What the plugin needs, and everything it does beyond Claude Code's own tools. Linux only.

- **Running agent code (`art98_render`).** A render runs the agent's scene script as Python on
  this machine, in a child process of the MCP server: outside Claude Code's Bash tool, its
  sandbox and its permission rules for commands. Three things guard it:
  - the `allow_render` option, off by default. Off, `art98_render` refuses with `disabled`.
  - a prompt on every render. The MCP server marks `art98_render` with
    `_meta["anthropic/requiresUserInteraction"]`, so Claude Code shows its permission prompt on
    every call, even in `acceptEdits`, `auto` and `bypassPermissions` modes, offers no "don't
    ask again", and ignores allow rules for it. Where nobody can answer (`dontAsk` mode, `-p`
    runs) Claude Code refuses the call. The prompt is shown for the stand-in backends too, though
    nothing runs there.
  - an approval bound to the content. The plugin's PreToolUse hook (`hooks/render_gate.py`)
    puts the scripts and the sha256 of the scene and the `animations/` modules it imports in the
    prompt, and adds a one-time `approval` nonce to the call's input, recorded with that sha256
    in `.approvals/`. The handler copies those scripts to a temporary folder, hashes the copy,
    and renders it only if the nonce is on record for the same scene and sha256; the record is
    removed either way. A declined prompt never reaches the server, so its nonce is never used and
    lapses after an hour. A nonce the model writes in is replaced by the hook's. With hooks
    turned off (`disableAllHooks`) or a hook that fails, the call carries no nonce and the render
    answers `not_approved`.
- **What is approved is what runs**, for the Python the plugin can see: if the scene or an
  `animations/` module it imports changes between the prompt and the render, the hashes differ
  and it refuses. Other files beside the scene (images, JSON) and folders holding no Python and
  no symlinks are linked in, not copied or hashed: a scene that runs their contents, for example
  with `exec(open(...).read())` or a dynamic import, runs content the approval didn't cover, and
  that content can change after approval.
- **The approval records are files** the hook writes and the server reads, because they are two
  processes. Anything that can write to the plugin's data folder can forge one, and in Claude Code
  the agent can write files (Write, Bash) after its own permission prompts. A forged record still
  needs a call that carries its nonce, and the hook replaces the nonce on every call, so a forged
  record only works if the hook isn't running.
- **The render's environment.** The child gets `PATH`, `HOME`, the locale, `ART98_*` settings and
  the VM token (`ART98_TOKEN`), none of Claude Code's other variables. It is not a sandbox: scene
  code can read and write whatever your user can, including files under `HOME`, and it can read
  the VM token. A render is stopped after 15 minutes, with anything it started.
- **The art98 library is bundled** in `vendor/art98/` (MIT, `vendor/LICENSE`), copied unchanged
  from the 98artware repo by `tools/vendor.py`, so it is pinned with the plugin;
  `vendor/VENDORED.md` names the source commit (the same one the Hermes plugin carries) and
  `art98_status` reports it. `desk.py` refuses to start if another `art98` module is already
  loaded. Run the VM's server from a 98artware checkout at that commit. The guest programs
  (`view.exe` and the like) are Windows binaries and are never shipped: point `guest_build` at
  `98artware/guest/build`. No PyPI packages are needed.
- **Network: local only.** The art98 VM's control API at the address in the client `art98.toml`
  (a unix socket for your user, or `127.0.0.1:7598`, token-authenticated). No other connections,
  no third-party services, no telemetry, no self-update.
- **One stored secret.** The VM token, as the sensitive `vm_token` option: Claude Code keeps it in
  the system's credential store and passes it to the MCP server as `ART98_VM_TOKEN`. The plugin
  never reads a token file. Hooks get every option as `CLAUDE_PLUGIN_OPTION_*`, the token
  included; the render gate never reads it.
- **Other subprocesses.** `art98_combine` runs `ffmpeg` and `ffprobe`, which must be on `PATH`.
  The MCP server and the hook run with `python3` (3.11 or newer) from `PATH`.
- **Threads.** One per tool call, so `art98_status` answers while a render runs.
- **Reads outside its data.** The guest programs folder (`guest_build`) and the client
  `art98.toml` (`client_folder`).
- **Writes.** Its data folder: recordings, animations, states, screenshots, `history.jsonl`,
  `.activity.json`, `.approvals/` and the render copies; a temporary folder per screenshot.
- **Guest control.** The tools move the mouse, type and start programs inside the Windows 98 VM,
  so the agent can already run anything in the guest. `art98_win32` (any Win32 call in the guest)
  is off unless `allow_win32` is on; that gate is about direct API calls, not a guest sandbox.
- **Environment variables it reads:** `ART98_BACKEND`, `ART98_SCREENSHOT_AFTER`,
  `ART98_ALLOW_WIN32`, `ART98_ALLOW_RENDER`, `ART98_RECORD_FPS`, `ART98_CLIENT`,
  `ART98_GUEST_BUILD`, `ART98_VM_TOKEN` (all set by `.mcp.json` from the options), the hook's
  `CLAUDE_PLUGIN_OPTION_*`, `CLAUDE_PLUGIN_DATA`, and `ART98_DATA` (tests).

Never point the plugin at art98's `work/` folder: it holds the Windows disk images and the
product key the user entered.

## Running it with the real backend (`drive`)

Set `backend` to `drive`. `DriveDesk` (desk.py) imports art98's bundled library and talks to the
VM container's API. Claude Code runs on the same machine as the VM, so no ports need forwarding.

- **VM side.** Keep the VM's host settings in their own folder (not the 98artware repo, whose
  `art98.toml` stays at its shipping defaults), with `[vm] work = "/path/to/98artware/work"` and a
  `token_file` outside `work/`. `art98 vm start` run from that folder starts the VM.
- **Plugin side.** Set `client_folder` to that same folder (the plugin reads only its
  `art98.toml`), `guest_build` to `98artware/guest/build`, and paste the token file's contents into
  `vm_token`.
- **How it drives.** Each action attaches (takes the VM's lock), acts, waits 0.3 s for the
  guest, and releases; the VM pauses in between with the desktop as it was. Screenshots read
  the paused screen without resuming it. A render runs `art98 render` in a child process with
  the same library; errors come back with the scene's line.
- **No live view.** Claude Code has no dashboard tab; screenshots come back with each action.

## Turning it on

1. Install it: in Claude Code, `/plugin marketplace add StanLukuvka/98artware-claude` (the repo
   is its own one-plugin marketplace, `art98-local`), then `/plugin install art98@art98-local`.
   Or from a shell: `claude plugin marketplace add StanLukuvka/98artware-claude` and
   `claude plugin install art98@art98-local`.
2. From a local checkout instead: the same with the checkout's folder in place of
   `StanLukuvka/98artware-claude`, or for one session without installing,
   `claude --plugin-dir "<checkout>"`.
3. Fill in the options when asked (or `/plugin` → art98 → Configure), then restart Claude Code.
   `/mcp` should list `plugin:art98:art98`.

## The skills

- `art98:art98` (`skills/art98/`) loads while the plugin is enabled: how to use the tools, render,
  fix a failed render and join videos.
- `/art98:status` and `/art98:render` are for you to type; the model doesn't run them on its own.
  They stand in for the Hermes dashboard's Status card, History and Render buttons.
- `art98-install` (`standalone-skills/art98-install/`) walks through installing art98 and this
  plugin. Plugin skills only exist once their plugin is enabled, so this one is installed on its
  own: copy the folder to `~/.claude/skills/art98-install/`.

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

## Next

- `set_state` and `record` on the real backend, once DriveDesk can do them (as in the Hermes plugin).
