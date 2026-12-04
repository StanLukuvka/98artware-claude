# art98 plugin for Claude Code

A plugin that lets Claude Code see and drive a real Windows 98 SE desktop through
[art98](https://github.com/StanLukuvka/98artware). Claude clicks, types and opens programs in the
VM, writes scene scripts, and renders them to video, asking you before every render.

![Notepad types a line, Paint draws and fills a heart, Minesweeper opens with one click, a Notepad is dragged by its title bar, and a message box is answered](docs/assets/hero.gif)

That clip is an art98 render: the kind of video Claude makes with this plugin.

It is the twin of the [Hermes plugin](https://github.com/StanLukuvka/98artware-hermes): the same
13 tools with the same schemas, and the same bundled art98 library.

## What you need

- Linux, Claude Code, and `python3` 3.11 or newer on `PATH`. No Python packages.
- art98 with its Windows 98 VM running on the same PC, **at the commit this plugin bundles**. See
  [Which art98 it uses](#which-art98-it-uses) before you clone.
- `ffmpeg` on `PATH`, to join videos.

You can look round the plugin without any VM: the `stub` and `demo` backends are stand-ins. They
do not click or type anything.

## Quick start

**1. Add the marketplace and install the plugin.** The repository is its own one-plugin
marketplace, named `art98-local`.

```bash
claude plugin marketplace add StanLukuvka/98artware-claude
```

```bash
claude plugin install art98@art98-local
```

Inside Claude Code, the same two steps are `/plugin marketplace add StanLukuvka/98artware-claude`
and `/plugin install art98@art98-local`.

**2. Fill in the options** when Claude Code asks. To look round without a VM, set `backend` to
`demo` and leave the rest empty. The status then says a VM is running and screenshots show a plain
teal screen. Only those two are faked: click, type and the other actions still answer
`not_connected` until you connect the real VM.

**3. Restart Claude Code.** `/mcp` should list `plugin:art98:art98`.

**4. Ask for something**, for example "What is the art98 status?". Or type `/art98:status`.

From a local checkout, use the checkout's folder in place of `StanLukuvka/98artware-claude`. For
one session without installing:

```bash
claude --plugin-dir /path/to/checkout
```

## Connect it to the VM

Set `backend` to `drive`. The plugin then talks to the VM that art98 runs. Claude Code runs on
the same machine as the VM, so no ports need forwarding.

1. Get art98 at the right commit and install Windows, following
   [that commit's quick start](https://github.com/StanLukuvka/98artware/tree/94f0fd3#from-nothing-to-a-video). You need your own Windows 98 SE disc and key.
2. Keep the VM's settings in a folder of their own, not in the 98artware checkout. Put an
   `art98.toml` there:

   ```toml
   [vm]
   work       = "/path/to/98artware/work"   # where art98 installed Windows
   token_file = "vm.token"                  # kept in this folder, outside work/
   ```

   art98's [configuration page](https://github.com/StanLukuvka/98artware/blob/94f0fd3/docs/setup/config.md) explains each key.
3. Start the VM from that folder. `art98` is not on `PATH`; it runs from the checkout:

   ```bash
   uv run --project /path/to/98artware art98 vm start
   ```
4. In the plugin's options, set `client_folder` to that same folder, `guest_build` to
   `98artware/guest/build`, and paste the token file's contents into `vm_token`.

Never point the plugin at art98's `work/` folder. It holds the Windows disk images and your
product key.

## Options

Claude Code asks for these when the plugin is enabled. Change them later under `/plugin` → art98
→ Configure, then restart Claude Code.

| Option | Default | What |
| --- | --- | --- |
| `backend` | `stub` | `drive` is the real VM; `stub` and `demo` are stand-ins |
| `screenshot_after` | on | Whether actions return a screenshot when Claude doesn't say |
| `allow_win32` | off | Lets Claude call Win32 functions in the guest (`art98_win32`) |
| `allow_render` | off | Lets Claude render its scene scripts (`art98_render`) |
| `record_fps` | 30 | Frame rate `art98_combine` writes, 1 to 60 |
| `client_folder` | | The folder with the client `art98.toml` (`drive` only) |
| `guest_build` | | `98artware/guest/build`, the guest programs such as `view.exe` |
| `vm_token` | | The VM's token, kept in the system's credential store (`drive` only) |

Claude can read the settings that are not secret, and has no tool to change any of them.

## What you get

- **13 tools**: status, screenshot, click, type, key, list windows, open a program, call Win32,
  revert to a clean desktop, save a scene, render it, join videos, and list what is stored.
- **The `art98:art98` skill**, which loads with the plugin and teaches Claude to use the tools,
  write scenes and fix a failed render.
- **Two commands for you to type**: `/art98:status` (the VM, scripts, videos and recent renders)
  and `/art98:render <script.py> [Scene]`.
- **An install skill**, `art98-install`, that walks through the whole setup. A plugin's skills
  only exist once the plugin is on, so this one is installed by hand: copy
  `standalone-skills/art98-install/` to `~/.claude/skills/art98-install/`.

Every action takes the VM for that one action and lets go, so the VM is paused in between with
the desktop as it was. There is no live view; a screenshot comes back with each action.

## Safety

A render runs Claude's scene script as Python on your machine, outside Claude Code's sandbox and
its permission rules for commands. So:

- Renders are off until you turn on `allow_render`.
- Every render then shows a permission prompt, in every permission mode, with no "don't ask
  again". Where nobody can answer, the render is refused.
- The prompt names the scripts and their hash. What you approve is what runs: if a script changes
  after the prompt, the render is refused.
- Direct Win32 calls (`art98_win32`) are off until you turn on `allow_win32`.
- The plugin connects to the VM on your own machine only. No other connections, no telemetry.

[Requirements and behaviour](docs/security.md) is the full statement: everything the plugin
reads, writes, runs and connects to, and what the approval does not cover.

## Which art98 it uses

The plugin carries its own copy of the art98 library in `vendor/`, so it does not use the one in
your checkout. The VM must be started from a 98artware checkout **at the same commit as that
copy**: art98 0.1.0, commit `94f0fd3`. In your 98artware checkout:

```bash
git checkout 94f0fd3
```

That is older than art98's current release, and its docs describe features this copy does not
have. `vendor/VENDORED.md` names the commit, and the `art98_status` tool reports it.

The links to art98 in this README go to that commit's pages, not to today's. Other tools in the
family, such as the Artware98 Crew app, need current art98, so they cannot share a checkout with
this plugin: keep a second clone for them.

[Development](docs/development.md#updating-the-bundled-art98) says how to bundle a newer one.

## The art98 family

`art98` is the library and the command. `98artware` is the name its repositories share.

| Repository | What it is |
| --- | --- |
| [98artware](https://github.com/StanLukuvka/98artware) | art98 itself: the library, the `art98` command, the VM and the scene docs. Start here. |
| [98artware-server](https://github.com/StanLukuvka/98artware-server) | A render server. Whoever hosts it runs the VM; everyone else sends a scene file over HTTP and gets an MP4 back, with no VM of their own. |
| [98artware-kirocrew](https://github.com/StanLukuvka/98artware-kirocrew) | Artware98, a Kiro Crew app. Agents see and drive the desktop, keep scenes in git and render them. |
| [98artware-hermes](https://github.com/StanLukuvka/98artware-hermes) | A plugin for the Hermes agent: tools to drive the desktop and render scenes, a dashboard tab with a live view, and a scene-writing skill. |
| **98artware-claude** (this one) | A plugin for Claude Code with the same tools as the Hermes plugin. |

## Docs

| You want to | Read |
| --- | --- |
| Know everything the plugin reads, writes and runs | [Requirements and behaviour](docs/security.md) |
| Find your way round the code, run the tests, or update the bundled art98 | [Development](docs/development.md) |
| Write a scene | art98's [tutorial at the bundled commit](https://github.com/StanLukuvka/98artware/blob/94f0fd3/docs/scenes/tutorial.md) |

## Status

The plugin is version 0.1.0.

- The 13 tools work with the real VM through the `drive` backend.
- Two more tools, `set_state` and `record`, are not available yet: the real backend cannot do
  them.
- It bundles art98 0.1.0, so scenes cannot use what art98 added later, such as `Desktop`
  options, `BigText`, `Hop` and `Shake`.
- Linux only. The VM and Claude Code must be on the same PC.

## Licence

MIT. See [LICENSE](LICENSE). The bundled art98 is MIT too (`vendor/LICENSE`). Windows 98 comes
from your own disc and key, and stays under Microsoft's licence.
