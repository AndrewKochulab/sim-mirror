# Checking motion with `sim_motion`

Use `sim_motion` when the claim is about how something moved -- scrolling without hitches, a header moving with the
content, a bar staying put through a bounce, a sheet settling in time -- and no person will watch a recording. A
screenshot shows only where things ended; `sim_screenshot` `frames` are too few and too far apart to judge motion.

1. Read `sim_snapshot` first and put the screen in its starting state with `sim_act` (scrolled to the bottom before
   checking a bounce there). Note refs for the elements whose motion matters.
2. Call `sim_motion` with the gesture as `steps` (as `sim_act` takes them), the elements to follow in `track`
   (`{"view": "e4"}` or `{x, y, w, h}` in points, under names of your own; `{"ref": "e4"}` for an element whose
   content redraws as it moves, followed by its bounds), anything that moves on purpose -- a
   clock, a caret, a spinner -- in `ignore`, and what must hold in `expect`.
3. Pick checks that state the claim: `moves_with` for two regions moving as one, `stays` for one that must not move,
   `still` for one whose pixels must not change at all (a bar that must not reopen or resize), `returns` for one that
   springs back, `monotonic` for one direction, `no_jump`, `max_hitch_ms`, `min_fps`, `settles_within_ms` and
   `responds_within_ms` for the screen as a whole; `no_layout_shift` for one that must not move unless touched.
   `jank_pct`, `max_frame_ms` and `max_long_task_ms` judge the app's own frame timings: on Android name `app`; an
   iOS simulator has none unless the host gives them, or `web_timings: true` measures an inspectable web view's
   page. A WKWebView reports no long tasks or layout shifts: those checks stay not judged there.
4. Read the answer's first line: pictures a second. A check is **not judged** when they came too slowly to tell, or a
   region left the screen or changed past recognising; never report it as passed. Android and phones without a
   cable screen give a few pictures a second: claim only coarse results there, or from frame timings.
5. `timeline: true` adds the log lines, crashes and console lines that came under each step: what the app said
   while it moved.
6. On a failure, look at the contact sheet (`return_image: true`, or the kept PNG): the failing picture and the one
   before it are on it. Report the check, its detail, the time, and the evidence path; the sheet and JSON report are
   local evidence like any other.

For a pressed state -- a tint or highlight while a finger is down -- use a `press` step with `hold_ms` and
`capture: true` in `sim_act`, or `sim_screenshot` with `press`; inspect the pressed picture and its changed share.
