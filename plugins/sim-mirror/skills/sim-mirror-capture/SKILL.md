---
name: sim-mirror-capture
description: Save screenshots or record app demos, bug reproductions and review evidence with SimMirror. Use for sim_screenshot save_to, sim_record, sim_motion checks of how motion and scrolling behaved, sim_matrix sweeps and sim_compare baselines; creating local evidence does not itself authorize uploading, committing or posting it.
---

# Capture verified evidence

Use available tools and live schemas. Identify device/app and the state to demonstrate. If source provenance matters,
check the build's source and `sim_app info`; report when no stamp is available.

1. For video, inspect `sim_record status` before preparing the screen. Unknown ownership blocks UI changes and
   starting/stopping until clarified; a label alone does not establish ownership. Prepare through snapshots and
   grounded actions. Avoid private notifications (a Focus on a phone; `recording.do_not_disturb` on Android),
   credentials and unrelated accounts. On a phone, check health for the capabilities needed.
2. For a still, use `sim_screenshot` with appropriate width/region and `save_to` in an allowed project/recording
   folder (a worktree of the project's repository is allowed too). Omit `region` for the full screen, pass
   `{"view": "e4"}` for the visible bounds of a current snapshot ref, or `{x, y, w, h}` for an area in points.
   `return_image: false` saves without image context when inspection is unnecessary. Inspect the image
   before claiming visual correctness. `frames` samples motion; it is not a timed video. A pressed state needs
   `press` (a held finger), since a tap's screenshot never sees it.
   To verify how something moved without a person watching, follow [motion checks](references/motion.md);
   for one screen across settings or devices, or against a baseline, follow [visual checks](references/visual.md).
3. Recheck recording status before starting video. Start with a clear `label`,
   suitable `max_seconds`, and `preset: "pr"` for a small review MP4; use `format: "gif"` or `"both"` when requested.
   `also: "pr"` keeps a small copy alongside the original. For a short animation use `fps: 60` or `120`, and
   `region` to keep one element or area. Act on a `warning:` from start (screen shown by screenshot) before
   recording, and report stop's capture line. Disclose accelerated playback for timing evidence.
4. Perform the flow with meaningful waits. A successful tap does not prove the destination was reached. On failure,
   inspect state before retrying; keep/report useful failure evidence instead of claiming success.
5. Stop a recording this task started, including after walkthrough failure. Rendering can continue after `stop`:
   follow `status`/`list` at bounded intervals until complete. Never copy future paths or partial files. A recording
   that reached its time limit can still be collected with `stop`.
6. Report completed paths, formats, sizes and what the evidence demonstrates. Restore task-changed settings;
   SimMirror manages the recording's demo status bar. On render failure, preserve the reported raw recording.

Upload, commit or post only when requested. Local paths are not public attachments. Use a supported upload interface
and verify the attachment, or give the person the local path to attach. Do not promise `gh` or a filesystem link
embeds a video in a PR.
