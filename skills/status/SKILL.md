---
name: status
description: Show the art98 VM's status, the stored scene scripts and recordings, and recent renders.
disable-model-invocation: true
allowed-tools: mcp__plugin_art98_art98__art98_status, mcp__plugin_art98_art98__art98_media
---

Show the user the art98 plugin's status: the VM, the stored scripts and videos, and recent
renders. Load the tools with ToolSearch (`+art98`) if they are deferred.

1. Call `art98_status`. One line: backend, connected or not, the VM state (`paused`, `running`,
   `off`, `none`), and what is running if `activity` is set. If it isn't connected, add its `note`.
2. Call `art98_media` with `kind: animations`, then with `kind: recordings`. List each as a short
   table, newest first: name, size, when (as a local time).
3. Read `${CLAUDE_PLUGIN_DATA}/history.jsonl` if it exists and show the last 10 renders, newest
   first: when, script, worked or its `code` and `message`, and the recording when it worked.
   No file means no renders yet.

Don't render, revert or act on the desktop. If `$ARGUMENTS` asks for more than this, say that
`/art98:status` only reports, and stop.
