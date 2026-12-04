# Requirements and behaviour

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
