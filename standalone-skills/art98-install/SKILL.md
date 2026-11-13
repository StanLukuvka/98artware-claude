---
name: art98-install
description: Set up art98 and its Claude Code plugin on this machine. Use when the user asks to install, set up or repair art98 or the art98 plugin, or when the art98 tools are missing or art98_status answers not_connected.
---

# art98 Install Skill

Walks the user through installing art98 (a Windows 98 SE VM that renders desktop scenes to
video) and the art98 Claude Code plugin that drives it. It checks each step and says what is
left. It does not use the plugin's tools; once setup works, the plugin's own `art98:art98`
skill takes over.

This is a standalone skill on purpose: plugin skills only load once their plugin is installed
and enabled, so the install guide can't live inside the plugin. Install it by copying this
folder to `~/.claude/skills/art98-install/`.

## When to Use

- The user asks to install, set up or repair art98 or the art98 plugin.
- `art98_*` tools are missing, or `art98_status` answers `not_connected` or no VM.

## Prerequisites

On the machine Claude Code runs on, the user needs:

- Linux, Docker (or Podman with `podman-docker`), Python 3.11+, `uv` and `ffmpeg`.
- Their own Windows 98 SE disc image (`.iso`) and its product key.
- About 3 GB of disk and 25 to 40 minutes for the one-time Windows install.

The user types the product key into art98 themselves. Never ask for it, store it, or put it in a
command. Never read, list or copy anything in art98's `work/` folder: it holds the disks and the key.

## How to Run

Claude Code runs on the host, next to the VM, so you can run the host steps yourself with Bash,
except `art98 up`, which the user runs because it asks for the key. Each command still goes
through Claude Code's permission prompt. Run `docker version` and `claude plugin list` first to
see what is there.

## Quick Reference

| Step | Who | Command |
| --- | --- | --- |
| Get art98 | you | `git clone https://github.com/StanLukuvka/98artware 98artware` |
| Check tools | you | `uv run art98 doctor` (from the checkout) |
| Install Windows, once | user | `uv run art98 up --iso /path/to/win98se.iso` |
| Start the VM | you | `uv run --project /path/to/98artware art98 vm start` (from the host settings folder) |
| VM state | you | `uv run --project /path/to/98artware art98 vm status` (same folder) |
| Install the plugin | user | `/plugin marketplace add StanLukuvka/98artware-claude`, then `/plugin install art98@art98-local` |
| Check it | you | `art98_status`, then `art98_screenshot` |

## Procedure

1. **art98 on the host.** Clone it, then run `uv run art98 doctor` and read its list. It is
   enough when it says the VM is usable once `art98 up` has run.
2. **Windows, once.** The user runs `uv run art98 up --iso <their iso>`. It asks for the key
   without echoing it, installs with no further input and stops. If it stops part way, the same
   command resumes. Wait for the user to say it finished.
3. **A host settings folder.** The token has to live outside `work/`, so the user can hand it to
   the plugin without anyone opening `work/`. Have the user make a folder (for example
   `~/art98-host/`) with an `art98.toml`:

   ```toml
   [vm]
   work       = "/path/to/98artware/work"
   token_file = "vm.token"  # in this folder, outside work/
   ```

   Run every `art98 vm` command from that folder, with `uv run --project /path/to/98artware art98 ...`.
   The plugin uses the same folder as its client folder: it reads only this `art98.toml`, never
   `work/`.
4. **Start the VM.** `art98 vm start` creates the token file if it is missing. The VM listens on
   a unix socket for this user (or on `127.0.0.1:7598` with `transport = "tcp"`). It stays up,
   paused, until `art98 vm stop`. The art98 library ships inside the plugin (`vendor/`); run the
   VM from a 98artware checkout at the commit the plugin's `vendor/VENDORED.md` names.
5. **Install the plugin.** The user adds its repo as a marketplace with
   `/plugin marketplace add StanLukuvka/98artware-claude` (or a local checkout's path) and
   installs it with `/plugin install art98@art98-local`.
   For one session only, `claude --plugin-dir <plugin folder>` loads it without installing.
   Installing changes the user's Claude Code settings, so they do it, not you.
6. **Point it at the VM.** When the plugin is enabled Claude Code asks for its options; later
   they are under `/plugin` → art98 → Configure. Set `backend` to `drive`, `client_folder` to the
   host settings folder from step 3, and `guest_build` to `98artware/guest/build` (the guest
   programs, built with `make -C guest`). Rendering is off until the user turns on
   `allow_render`: a render runs the agent's script as Python on this machine, outside Claude
   Code's sandbox. Explain that and let the user decide; don't turn it on for them. With it on,
   Claude Code still asks the user to approve each render.
7. **Give it the token.** The user pastes the contents of the token file from step 3 into the
   plugin's `vm_token` option (kept in the system's credential store). Don't read or copy the
   token yourself; `art98_status` says `no VM token` until it is set. Restart Claude Code after
   changing options, so the MCP server starts with them.

## Pitfalls

- `busy` from a check means a render holds the VM. Wait and try again; it is not broken.
- `art98 up` takes 25 to 40 minutes. Don't treat a quiet terminal as a hang.
- On rootless Podman, `docker` may point at the wrong socket. If the VM container is missing
  from `docker ps`, check which engine `art98 vm start` used.
- Running a `vm` command from the wrong folder uses the wrong settings: a different socket and
  a different token.
- If `DOCKER_HOST` points at a different engine than the one that runs the VM, unset it for art98
  commands.
- Don't stop, restart or rebuild the VM while the user or another session is rendering.
- Kill a stray VM with `art98 vm stop`, never `pkill -f qemu-system-i386`.

## Verification

- On the host, `art98 vm status` says the VM is running or paused.
- In Claude Code, `/mcp` lists `plugin:art98:art98` as connected, and `art98_status` shows
  `connected: true`, backend `drive`.
- `art98_screenshot` returns the Windows 98 desktop.
- `/art98:status` shows the VM as paused and the backend as drive, connected.
- Optional: render a short scene with `art98_render` (the user approves it) and check it appears
  in `/art98:status`.
