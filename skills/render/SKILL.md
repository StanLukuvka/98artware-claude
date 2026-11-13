---
name: render
description: Render one art98 scene script from animations/ to a video in recordings/.
argument-hint: "<script.py> [SceneClass]"
disable-model-invocation: true
---

Render the art98 scene the user named. Arguments: `$ARGUMENTS` (a script in `animations/`, then optionally a scene class).

1. If no script was given, call `art98_media` with `kind: animations`, list the scripts and ask
   which one. Load the art98 tools with ToolSearch (`+art98`) if they are deferred.
2. Name the output after the script: `<stem>.mp4`, or `<stem>_<Scene>.mp4` when a scene class
   was given. Say first that this replaces an earlier video of that name, if `art98_media` with
   `kind: recordings` lists one.
3. Call `art98_render` with `animation`, `output` and `scene` (only if given). Claude Code asks
   the user to approve it, naming the scripts and their sha256: this command doesn't skip that.
4. Report the result: the recording's name and size, or the error with the scene's line. On
   `render_failed`, offer to fix the script (the art98 skill says how); don't fix it unasked.
   On `disabled`, `not_approved` or a declined prompt, stop and say why.
