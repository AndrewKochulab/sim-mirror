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
  your last snapshot, or `{"x", "y", "w", "h"}` in points. Each is followed picture by picture as its content moves.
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

## Reading pictures a host took itself

`sim_mirror.api.analyse_motion(frames, *, scale=1.0, track=None, ignore=(), expect=(), gestures=(), settled=True)`
reads pictures a host took itself -- `(seconds, JPEG or PNG bytes)` pairs -- and returns the same report, checks and
`passed`. Regions and parts left out are `(x, y, w, h)` in points, `scale` is pixels per point, and gestures are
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

- It sees pixels, not the view tree: a region is followed by its content, so a region whose content changes as it
  moves -- a cell that redraws, a title that fades -- may be lost; `still` and `changed_pct_max` say how much changed.
- One capture is at most 15 s and 2400 pictures.
- Times are this Mac's clock, as `sim_act`'s are; a picture's time is halfway between asking for it and having it.
