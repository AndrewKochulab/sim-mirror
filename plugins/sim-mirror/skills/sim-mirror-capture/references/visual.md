# Visual checks with `sim_matrix` and `sim_compare`

Use `sim_matrix` when the claim is about one screen across settings -- it fits in landscape, survives the largest
text sizes, reads in dark mode -- and `sim_compare` when the claim is that a screen still looks as it did, or as a
design says.

## A sweep

1. Read `sim_snapshot` and bring the app to the screen, or give `relaunch` (the bundle id) and `steps` that reach it
   from launch: they run in every cell, after its settings are made, so refs must hold in every layout -- prefer
   coordinates or refs that exist in all of them, or a `relaunch` plus deep link.
2. Name only the axes the claim needs: each value multiplies the cells (32 at most, `max_s` 300 s by default).
   `orientation` needs a simulator with the native helper or an Android device; `reduce_motion` cannot be set on a
   simulator. Add `devices` (UDIDs from `sim_device list`) only for devices no other agent uses.
3. Read every cell line: `FAILED` names the step that failed; `skipped` says why; `restored` must say each setting
   was put back -- report any `could not put back` to the person. A `diff_pct` near 0 between cells that should
   differ, or a large one between cells that should match, is worth a look at the contact sheet (`return_image`).
4. Inspect the sheet before claiming a layout is right: the diff only says that pictures differ, not that either is
   correct. `audit: true` runs `sim_audit` in every cell and lists each cell's findings -- the quickest way to find
   the one combination where text is cut or a control is covered; findings never fail a cell.

## A comparison

1. Wait for the screen to settle (a `sim_act` `stable` wait), then save the baseline once the screen is right: `sim_compare` with `reference` (a path in the project, e.g.
   `baselines/settings.png`) and `save_baseline: true`. It refuses to replace one unless `overwrite: true` -- replace
   only when the person agreed the new look is right.
2. Compare later with the same `reference`, the same `region` if any, and `mask` for what changes on its own: the
   status bar clock, the home indicator, a caret, timestamps, avatars.
3. A pass is evidence the screen matches; a `FAIL` lists boxes in points -- look at the kept picture (or
   `return_image`) and say what changed there, not only that something did. "not compared" means another shape:
   another orientation or device than the baseline's.
4. In CI, tests save screenshots and `sim-mirror compare BASELINE SHOT --diff OUT.png` exits 1 on a difference and 2
   when it could not compare; upload `--diff` as the job's artifact.

Baselines and evidence are local files: commit or upload them only when asked.
