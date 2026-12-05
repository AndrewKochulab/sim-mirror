# Motion checks: `sim_motion`

A screenshot shows where things ended; a recording shows how they got there, but only to a person who watches it.
`sim_motion` lets an agent check motion itself: it plays steps while taking pictures of the screen many times a second,
reads them, and answers with what moved, how smoothly and where to -- and, given checks, whether each one held. A
header that should move as one with the content during pull-to-refresh, a bar that should stay put while a list
bounces, a sheet that should settle within half a second: each becomes one call with a pass or a fail, the picture
it failed at, and a contact sheet to look at.

It adds a tool, `sim_motion`, and a function, `sim_mirror.api.analyse_motion`, for a host with pictures of its own.
Nothing else changes.

## A call

```json
{
  "steps": [{"drag": {"path": [[200, 300], [200, 600]], "ms": 600}}],
  "track": {"header": {"view": "e3"}, "list": {"view": "e8"}},
  "expect": [
    {"moves_with": ["header", "list"], "tolerance_pt": 2},
    {"returns": "header"},
    {"no_jump": "header"},
    {"max_hitch_ms": 50},
    {"settles_within_ms": 1500}
  ]
}
```

- **`steps`** are `sim_act`'s, played the same way (the same refusals, `confirm`, `allow_stale` and `steal`). Leave
  them out to measure the screen as it is -- an animation already running, or one the app starts by itself.
- **`track`** names up to 4 regions to follow, by names of your own: `{"view": "e4"}` for an element's bounds from
  your last snapshot, or `{"x", "y", "w", "h"}` in points -- each followed picture by picture as its content moves --
  or `{"ref": "e4"}`, the element itself, placed by its bounds read again and again while the pictures are taken
  ([Following an element](#following-an-element)).
- **`app`** names the app whose own frame timings to read -- an Android package; leave it out for the app in front
  ([Frame timings](#frame-timings)).
- **`ignore`** leaves up to 8 parts of the screen out of every measure -- a clock, a blinking caret, a spinner that
  is meant to spin -- named the same way.
- **`expect`** lists up to 12 checks (below).
- **Pacing**: `fps` asks for pictures a second (10 to 120, default 60); `width` is how wide each is (120 to 600 px,
  default 240: wider is finer and slower); `before_ms` (default 200) is taken before the steps start; the capture
  ends once the screen has held still for `settle_ms` (default 500) after the steps, or at `max_ms` (default 5000).

A call with steps drives the device, so it is held like `sim_act` (`device.exclusive`); one without steps is held
too, since a measure taken while another agent touches the screen measures that agent.

## The answer

A summary, then the report as JSON:

```
captured 20 pictures in 0.32s (60 a second, longest gap 17ms) at 100x200px
gestures: drag +50..+200ms
motion: 1 run (+33..+233ms), 60 changed pictures a second, longest hold 0ms, 0 hitches over 50ms, 0 jumps
settle: last change +233ms, 33ms after the last gesture
header: out to 0,60pt, ended at +0,+0pt, peak 602pt/s, overshoot 0pt, turned back, 18% of its pixels changed at most
list: out to 0,60pt, ended at +0,+0pt, peak 602pt/s, overshoot 0pt, turned back, 18% of its pixels changed at most
checks: 5 of 5 passed
  pass {"moves_with": ["header", "list"], "tolerance_pt": 2.0}: header and list stayed within 0.0pt of each other
  pass {"returns": "header"}: header went out 60.0pt and ended 0.0pt from where it began (overshoot 0.0pt)
  ...
evidence: <recording folder>/motion/20261203-101500-pull.png · <recording folder>/motion/20261203-101500-pull.json
```

The report holds:

| Key | What |
|---|---|
| `frames`, `duration_ms`, `size`, `scale` | how many pictures, over how long, their size in pixels, and pixels per point |
| `sampled_fps`, `longest_gap_ms` | how fast pictures actually came: every judgement below is only as fine as this |
| `gestures` | each gesture played, `kind`, `start_ms` and `end_ms`, from the device's own announcements |
| `motion.runs` | each run of motion: changed pictures close together, with its pace and holds |
| `motion.hitches` | holds mid-motion longer than `max(50 ms, 2.5 × the sampling interval)`, each with its picture and time |
| `motion.jumps` | a change in one picture with stillness either side -- content that appeared or vanished rather than moved |
| `settle` | whether the screen held still before the capture ended, its last change, and how long after the last gesture |
| `regions.<name>.followed`, `reads`, `read_every_ms`, `interpolated`, `resized_pt` | for a region tracked by its ref: `"bounds"`, how many times its bounds were read and how far apart, that it was placed between reads, and how much its size changed |
| `timings` | each source of frame timings ([Frame timings](#frame-timings)) |
| `regions.<name>` | the region's `path` (`[frame, dx, dy]` in points from where it began), `final`, `extent`, main `axis`, `peak_speed_pt_s`, `overshoot_pt`, `monotonic`, its own `jumps`, `worst_fit`, `lost_at_ms`, `changed_pct_max` and `first_change_ms` |
| `timeline` | each picture's time and changed share, for a host that draws its own chart |
| `checks`, `passed` | each check's verdict, and whether all passed (`null` with no checks) |

A failed step, or any check that failed or was not judged, makes the answer an error.

## Checks

Each check is an object naming one check, its options beside it. Each is **passed**, **failed** -- with the picture
and the time it failed at -- or **not judged**, when the capture cannot say: pictures too far apart to see a 50 ms
hitch, a region that left the screen or changed past recognising, or no gesture to time a response from. Not judged
is never passed.

| Check | Passes when | Options |
|---|---|---|
| `{"max_hitch_ms": 50}` | motion never held still longer than this mid-run | -- |
| `{"min_fps": 50}` | the screen changed at least this many times a second while moving | -- |
| `{"settles_within_ms": 600}` | the screen held still within this long of the last gesture's end (of the capture's start, with no steps) | -- |
| `{"no_jump": true}` | nothing on screen appeared or vanished in one picture | -- |
| `{"no_jump": "header"}` | the region never moved more than 12 pt in one picture | -- |
| `{"responds_within_ms": 100}` | the screen -- or `region` -- changed within this long of the first gesture's start | `region` |
| `{"moves_with": ["header", "list"]}` | the two regions moved by the same amount, picture by picture | `tolerance_pt` (2) |
| `{"monotonic": "list"}` | the region never turned back along its axis | `axis` (`"x"`, `"y"`; its main one), `tolerance_pt` |
| `{"returns": "header"}` | the region ended where it began | `tolerance_pt` |
| `{"stays": "bar"}` | the region never moved from where it began | `tolerance_pt` |
| `{"still": "bar"}` | the region's own pixels never changed: no move, fade, resize or redraw | `max_changed_pct` (0) |
| `{"no_layout_shift": "label"}` | the region moved no more than `tolerance_pt` in all, outside each gesture and the `grace_ms` after it: content that moved when nothing touched it | `tolerance_pt` (1), `grace_ms` (500) |
| `{"no_layout_shift": true}` | a host's or a page's measured layout shifts scored no more than `max_score` in all | `max_score` (0) |
| `{"jank_pct": 5}` | at most this share of the app's frames were janky, by every source that measured them | -- |
| `{"max_frame_ms": 32}` | no frame took longer than this to draw (its 99th percentile where a source gives no single frames) | -- |
| `{"max_long_task_ms": 50}` | a host's longest task on its main thread was no longer than this | -- |

The last four come from [frame timings](#frame-timings), and are not judged when no source measured any.

`stays` and `still` differ: a tab bar that shrinks in place stays but is not still. To check a bar keeps its minimised
state through the bounce at the bottom of a list, scroll to the bottom first with `sim_act`, then:

```json
{
  "steps": [{"swipe": {"from": [200, 600], "direction": "up"}}],
  "track": {"bar": {"view": "e20"}},
  "expect": [{"still": "bar", "max_changed_pct": 1}, {"stays": "bar"}]
}
```

## Evidence

Each call keeps, unless `evidence` is `false`, a contact sheet (PNG) and the report (JSON) in the recording folder's
`motion/` folder, readable only by you, named by time and `label`; the newest `recording.keep` are kept. The sheet
shows up to 12 pictures -- each failed check's picture and the one before it, then jumps, hitches, the first and last,
then pictures spread over the motion -- each captioned with its time and why it was picked, tracked regions outlined
in their colours. `return_image` returns the sheet with the answer.

## Platforms

Pictures come as fast as the device's screenshots, and the answer says how many a second it got. A check that needs
finer pictures than it got is not judged rather than guessed.

| Device | Screenshots | Good for |
|---|---|---|
| iOS simulator, through the native helper | a few milliseconds | every check, at 60 a second |
| iOS simulator through idb | tens of milliseconds | most checks; `max_hitch_ms` under about 50 may not be judged |
| iOS simulator through simctl (view-only) | about a second | `stays`, `returns`, `settles_within_ms` without steps, coarsely |
| A macOS app | the native helper's window capture | every check, at the rate the answer reports |
| A cabled iPhone or iPad with its cable screen | 6 to 24 ms | every check; steps need WebDriverAgent (tier 2) |
| An iPhone or iPad without it (WebDriverAgent or devicectl) | about a second | coarse `stays` and `returns` only |
| Android, with or without scrcpy | about 0.2 s (`screencap`) | `stays`, `returns`, `settles_within_ms` and `still`, coarsely; not hitches or jumps |

The agent cursor the viewer draws is never in a screenshot, so it never counts as motion; on a Mac the helper's
overlay is a window of its own, which the app window's capture leaves out.

## Following an element

`{"view": "e4"}` takes the element's bounds once and then follows its pixels: a cell that redraws as it moves, or a
title that fades, may be lost. `{"ref": "e4"}` follows the element itself. While the pictures are taken, the screen's
elements are read again as fast as the device answers -- no faster than the pictures -- and the ref is found in each
read the way your snapshot's refs are kept across snapshots, so a moved or resized element is still `e4`. Between
reads its place is interpolated in a straight line, and the answer says so:

```
square (by its bounds: 65 reads every 25ms, placed between reads; resized 0pt): out to 302,0pt, ...
```

Every check that takes a region takes one tracked by its ref. A read that finds the element gone leaves the region
lost from then on, as a region whose pixels fit nowhere is; a read that fails ends the reads, keeps the pictures and
says why (`bounds_error`). Your own snapshot is never replaced by these reads. It needs a device whose elements can be
read (`sim_snapshot` without falling back to pixels); how often they can be read depends on the device -- every 20 to
110 ms on an iOS simulator through the native helper, depending on how busy the app is.

## Frame timings

Pictures say what the screen showed; the app knows what it drew. Sources of the app's own frame timings are read
around the capture -- cleared as it begins, read once it settles -- and reported under `timings` and a `frames:` line:

```
frames: android-gfxinfo (com.example.app): 50 frames, 12% janky, frame time p50 31ms, p90 40ms, p99 53ms, max 60.75ms, 0 missed vsync
```

Each source has `source`, `app`, `frames`, `janky_frames`, `jank_pct`, `frame_ms` (`p50`, `p90`, `p95`, `p99`,
`max`), `missed_vsync`, `long_tasks` (`[{at_ms, ms}]`), `layout_shifts` (`[{at_ms, score}]`), `note`, `measured` and
`unmeasured`. A source that could not be read is listed with `measured: false` and why in its `note`; it never fails
the capture. `unmeasured` lists what a source could not see -- `long_tasks`, `layout_shifts` -- so a check of it is
not judged from that source, and says why.

| Device | Source |
|---|---|
| Android | `dumpsys gfxinfo <app> reset` before the steps, `dumpsys gfxinfo <app> framestats` after: Android's own counts of frames, janky frames, percentiles and missed vsyncs, and each recent frame's time (`FrameCompleted - IntendedVsync`, frames Android itself leaves out excluded). Finer than the pictures adb can take. |
| A host | its `seams.FrameTimingSource` -- `Runtime.build(frame_timings=...)` -- asked to `begin` and `end` at the same moments, answering with the keys above -- `frame_ms` as each frame's milliseconds, `long_tasks` and `layout_shifts` as `{"at_ms", "ms"}` and `{"at_ms", "score"}` from when it began: a web view's `requestAnimationFrame` intervals, long tasks and layout shifts, or an app's own log. |
| A web view's page | `web_timings: true`: the inspectable page in front (or `app`'s), through its inspector -- its `requestAnimationFrame` intervals, and its long tasks and layout shifts where its engine reports them. WebKit reports neither, and says so ([Web content](web-content.md#the-pages-frames-in-sim_motion)). Source `web`. |
| iOS simulator | none of its own (below) |
| A real iPhone or iPad, a macOS app | none yet |

**Why not Instruments on the iOS simulator.** `xctrace` (Xcode 16 and 26, an iOS 26.5 simulator) was tried with each
template that measures frames: *Animation Hitches* records nothing and says `Hitches is not supported on this
platform`; the *SwiftUI* template says `The SwiftUI instrument is not supported on the Simulator`; *Game Performance*
did not finish a 3-second recording within 90 seconds. The simulator draws through the Mac's GPU, not the device's
render server, so the hitch data Instruments reads on a device does not exist there. An app can still report its own
frames -- a `CADisplayLink` that writes each interval somewhere a host reads -- and the host gives them through
`FrameTimingSource`; [`examples/motion-lab`](../examples/motion-lab) does exactly that.

**Why Android's pictures stay coarse.** scrcpy streams H.264, and decoding it needs a video decoder (FFmpeg) that
SimMirror does not ship; its pictures are `screencap`, about five a second. Android's own frame statistics are what
make hitches visible there: `jank_pct` and `max_frame_ms` judge them, frame by frame.

## Reading pictures a host took itself

`sim_mirror.api.analyse_motion(frames, *, scale=1.0, track=None, ignore=(), expect=(), gestures=(), settled=True,
views=None, timings=())` reads pictures a host took itself -- `(seconds, JPEG or PNG bytes)` pairs -- and returns the
same report, checks and `passed`. `views` places regions by bounds the host read itself -- a name to a list of
`(seconds, (x, y, w, h) or None)` -- as `{"ref": ...}` does; `timings` lists frame timings shaped as a
`FrameTimingSource` answers, their times from the first picture. Regions and parts left out are `(x, y, w, h)` in points, `scale` is pixels per point, and gestures are
`(kind, start_s, end_s)`. A malformed check, or a picture that cannot be decoded, is a `ValueError`. It is pure:
no device, no files, no event loop.

## How it works

- **Capture** (`core/motion.py`) polls the session's screen for screenshots on a schedule, and the device's event bus
  for the gestures its steps announce -- each gesture's start and end, as the viewer draws them. A screenshot slower
  than the schedule carries on from now rather than catching up. Each picture is decoded as it comes, to know when the
  screen has held still; a screen that cannot be read ends the capture, keeping what was taken and saying why.
- **Analysis** (`perception/motion/`) is Pillow only. A picture changed when more than 0.05% of its pixels moved by
  more than 16 grey levels (parts left out painted flat first). Changed pictures within 0.25 s of each other are one
  run; unchanged pictures inside a run are a hold.
- **Following a region** is block matching: the region's first content is looked for in each picture near where its
  velocity says it went, coarse at half size, then to the pixel, then between pixels by a parabola through the fits
  either side. A poor fit is looked for three times as far out; content that fits nowhere (a mean difference over 40
  levels) keeps its last place and is reported lost from that picture.
- **Why screenshots and not the H.264 stream**: every connector that can take a screenshot works, with no decoder to
  ship, and each picture is whole rather than a delta whose timing the encoder chose. The cost is the rate on slow
  connectors, which the answer reports rather than hides.

## Limits

- A region tracked by `view` or a rectangle is followed by its content, so one whose content changes as it moves -- a
  cell that redraws, a title that fades -- may be lost; track it by `ref` instead. Between two reads of its bounds a
  `ref` region is placed in a straight line, so a bounce shorter than the reads' interval is smoothed away.
- One capture is at most 15 s and 2400 pictures.
- Times are this Mac's clock, as `sim_act`'s are; a picture's time is halfway between asking for it and having it.
