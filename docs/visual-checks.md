# Visual checks: `sim_matrix` and `sim_compare`

Two tools for questions a single screenshot cannot answer:

- **`sim_matrix`** asks how one screen looks across settings. It plays the same steps and takes one picture in every
  combination of orientation, text size, appearance, contrast and reduce motion, and optionally on several devices. It
  then puts every setting back and answers per cell, with a contact sheet.
- **`sim_compare`** asks whether a screen still looks as it did. It compares the screen, a region of it, or a saved
  picture with a reference picture -- a baseline saved earlier or a design export -- as a person would compare them. It
  answers pass or fail, the share of pixels that differ and boxes around what differs.

Alongside them come a command, `sim-mirror compare`, which compares two picture files with no daemon and no device for
a CI job, and a function, `sim_mirror.api.compare_images`, for a host with pictures of its own. Nothing else changes.

## `sim_matrix`

```json
{
  "orientation": ["portrait", "landscape_left"],
  "text_size": ["large", "accessibility-large"],
  "appearance": ["light", "dark"],
  "relaunch": "com.example.app",
  "steps": [{"tap": "e7"}],
  "label": "settings screen",
  "return_image": true
}
```

**Axes.** Give at least one. Each lists 1 to 6 different values, and every combination of them is one cell.

| Axis | Values |
|---|---|
| `orientation` | `portrait`, `landscape_left`, `landscape_right`, `upside_down`. Needs the native helper on a simulator, or an Android device. A real iPhone is turned in the hand, so this is refused there. |
| `text_size` | content-size categories, `extra-small` to `accessibility-extra-extra-extra-large`, as `sim_device text_size` takes them |
| `appearance` | `light`, `dark` |
| `contrast` | `false`, `true` (increased contrast) |
| `reduce_motion` | `false`, `true`. A simulator cannot set it (simctl has no way to), so the sweep ends there saying so. A real device and an Android device can. |
| `devices` | 1 to 4 UDIDs. Every combination runs on each, one device after another. Each must be yours or no other agent's. |

**In every cell**, in order:

1. The settings that differ from the cell before are made.
2. `relaunch` starts that app fresh, if given.
3. `steps` are played, as `sim_act` plays them, with the same `confirm`, `allow_stale` and `steal`.
4. `wait` is waited (default `{"settle_ms": 500}`).
5. The screen is read for its digest.
6. A picture `width` pixels wide (default 300) is taken, of `region` if given.

**Limits.**

- At most 32 cells, counting devices.
- The sweep runs at most `max_s` seconds (30 to 600, default 300). Cells left when that time is spent are answered
  `skipped: out of time`.
- A setting the device refuses ends the sweep at that cell, with why.

**Putting back.** Every setting a device's cells changed is put back to what the device had before the sweep, newest
axis first, then the orientation. This happens however the sweep ended: done, out of time, refused, or an error. The
answer's `restored` says what was put back. A setting that could not be put back fails the sweep and is said with why.
The device's settings are read before anything changes; a sweep that cannot read them is refused with nothing changed.

**The answer** has one line per cell: the cell, `ok` or `FAILED` (the first step that failed), the snapshot digest
and element count, and how much its picture differs.

Every picture is compared, as `sim_compare` compares (ΔE over 6), with the `base` cell (default 1). A cell of another
shape, such as a landscape cell when the base is portrait, is compared with the first cell of its own shape instead.
`diff_with` names the cell it was compared with. The data has, per cell:

- `cell`, `name`, `device` and `settings`
- `steps`, `failed` and `skipped`
- `digest`, `elements` and `size_pt`
- `screenshot`
- `diff_pct`, `diff_with` and `diff_note`
- `checks`

It also has `base`, `duration_s`, `limits`, `ended`, `restored`, `passed` and `evidence`.

**Audit in every cell.** `audit: true` runs [`sim_audit`](web-content.md)'s native and web checks on the screen as each
cell left it, after its picture. The cell's `checks.audit` has `line` (the audit's own head), the counts `error`,
`warning` and `info`, `kinds` (each kind of finding and how many), `listed` (the first 5 findings, as `sim_audit`
says them) and `notes`. The answer lists the head and those findings under each cell, and the contact sheet's caption
counts them. Findings never fail a cell: the sweep says in which combination a screen breaks, the audit says how.

The sweep is an error result when a cell failed or was skipped, or a setting was not put back.

**Evidence.** The recording folder's `matrix` folder keeps one folder per sweep, for its owner alone:

- `cell-NN-<name>.jpg`, one picture per cell
- `sheet.png`, the contact sheet: every cell captioned, with a failed cell framed in red
- `report.json`

The newest `recording.keep` sweeps are kept. `return_image: true` also shows the sheet.

On Android, orientation is the device's rotation, text size its font scale and appearance its night mode, all through
adb, as `sim_device` sets them.

## `sim_compare`

```json
{"reference": "baselines/settings.png", "mask": ["e2", {"x": 0, "y": 0, "w": 402, "h": 54}]}
```

- **`reference`** is the picture to compare with: a PNG or a JPEG, read only from where `sim_screenshot` may save.
  That is the project's folder, the folders the client works in, another checkout of the same repository, or the
  recording folder. A name with no ending is a `.png`.
- **What is compared.** By default, the screen. `region` (a ref, `{"view": ref}` or `{x, y, w, h}`) compares part of
  it. `image` compares a saved picture instead, read from the same places, with `scale` its pixels per point (default
  1).
- **`mask`** lists up to 8 parts left out, such as a clock, a caret or an avatar: refs or `{x, y, w, h}` in the
  screen's points. On a saved `image`, masks are rectangles in its points.
- **`tolerance`** is the colour difference (CIE ΔE76, 0.5 to 100, default 6) above which a pixel differs. 2 is about
  what a person notices side by side; 6 lets JPEG and resampling noise pass. **`threshold_pct`** is the share of
  unmasked pixels that may differ and still pass (0 to 100, default 0.01: about 35 pixels of an iPhone screen, so a changed digit fails).

**How it compares.**

1. Both pictures are brought to the points the compared one shows. A baseline taken at another width, or a design
   exported at 3x, compares all the same.
2. Both are softened by a pixel.
3. They are compared in Lab colour.
4. Areas of differing pixels are boxed in points, the largest first. At most 12 boxes are listed, with how many
   smaller ones there are; specks too small to box still count in the share.

A reference whose shape differs from the compared picture by more than 2% (a landscape baseline for a portrait screen)
fails with "not compared" and why, rather than being stretched.

**The answer** is `pass` or `FAIL`, the share that differs, the limit, the largest ΔE, how much was masked, and a line
per box:

```
compared the screen with /path/to/baselines/settings.png
FAIL: 0.07% of pixels differ (limit 0.01%, ΔE over 6; largest ΔE 19), 8.9% masked
  differs at x 157 y 323 w 88 h 11 pt (23% of it)
evidence: …/compare/20261205-181444-iphone-changed.compare.png · ….compare.json
```

The data has these keys:

- `passed`, `changed_pct`, `threshold_pct`, `tolerance`, `max_delta` and `masked_pct`
- `size_pt`, `boxes` (each `x`, `y`, `w`, `h`, `changed_pct`), `more_boxes` and `shape`
- `reference`, `compared` and `evidence`

A comparison that fails is an error result.

**Evidence.** The picture has three panels: the reference, the compared picture with each box outlined, and a heat map
of where they differ, with masks hatched. It and the report as JSON are kept in the recording folder's `compare`
folder. The newest `recording.keep` are kept. `return_image: true` shows the picture.

**Baselines.** `save_baseline: true` saves the screen, or the region, as the file `reference` names, PNG or JPEG by its
ending. The next call without it then compares with it. It is refused when the file is there already, unless
`overwrite: true`. It is also refused with arguments only a comparison uses. It takes the screen as it is now, so wait
for the screen to settle first (a `sim_act` wait such as `{"stable": {"for": "Title", "ms": 1500}}`): a baseline taken
during a launch or an animation fails every comparison after it. Mask what changes on its own -- the status bar's
clock and the home indicator, whose colour follows what is behind it -- in the comparisons.

## In CI: `sim-mirror compare`

Keep the baselines in the repository, and have the tests save screenshots, for example with `sim_screenshot save_to`
or the test runner's own attachments. Then compare each with its baseline in the CI job:

```sh
sim-mirror compare baselines/settings.png build/screens/settings.png \
  --scale 3 --mask 0,0,402,54 --diff build/diffs/settings.png
```

- **Exit codes.** It exits **0** when the picture passes, **1** when it differs and **2** when it could not compare
  (a file missing or not a picture, or too many masks). A job fails on any exit but 0.
- **`--diff`** writes the side-by-side picture. Upload it as the job's artifact so a reviewer sees what changed.
- **`--json`** prints the report, as `sim_compare`'s data, instead of the lines.
- **Arguments.** `--scale` is the picture's pixels per point, which sets the points that masks and boxes use.
  `--mask X,Y,W,H` may be repeated, up to 8 times. `--tolerance` and `--threshold` are as above.

It needs no daemon, simulator or Xcode, only SimMirror installed, so it runs on any CI runner with Python. When a
change is meant to change the screen, save a new baseline (`sim_compare save_baseline: true, overwrite: true`, or copy
the new screenshot over it) and commit it with the change, so the review shows both pictures.

## For a host

`sim_mirror.api.compare_images(reference, actual, *, size=None, masks=(), tolerance=6.0, threshold_pct=0.01)` compares
two encoded pictures (PNG or JPEG bytes). `size` is the points the actual picture shows, its pixels when omitted, and
`masks` are `(x, y, w, h)` rectangles in those points. It answers `(report, picture)`: the report as `sim_compare`'s
data, without its paths, and the side-by-side evidence as PNG bytes. It raises `ValueError` for a bound out of range
or a picture that cannot be decoded.
