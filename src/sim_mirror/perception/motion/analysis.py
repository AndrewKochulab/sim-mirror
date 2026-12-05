# SPDX-License-Identifier: Apache-2.0
"""A run of pictures of the screen, read as motion.

Each picture is compared with the one before (`frames.change`). A picture in which more than `NOISE` of the pixels
changed is a **changed** one; the rest show the screen holding still. From that:

* **runs** -- changed pictures no more than `RUN_GAP_S` apart are one motion. A run starts at the still picture before
  its first change and ends at its last. Its pace is its changed pictures a second.
* **holds and hitches** -- inside a run, the time from one changed picture to the next across at least one picture
  that did not change is a hold: the screen was seen standing still mid-motion. A hold longer than `hitch_s` -- the
  larger of `HITCH_FLOOR_S` and `HITCH_INTERVALS` times the usual time between pictures -- is a hitch. A gap between
  two pictures with none between them is the capture's own pace, not the app's, and never a hold.
* **jumps** -- a run of one changed picture, still before and after, whose change covers at least `JUMP_SHARE` of the
  screen: something changed in a single picture rather than animating.
* **settling** -- the last changed picture, and how long after the last gesture it came.
* **regions** -- each named region's content followed (`tracking`), as a path in points from where it began; and its
  own pixels at the place it began, changed or not, picture by picture. A region that is an element followed by its
  bounds (`views`) is placed from reads of the screen's element tree instead: in each picture, between the reads
  either side of it, in a straight line -- the reads are fewer than the pictures, and the report says how many.
* **timings** -- what the app itself said of its frames (`timings`), carried into the report for the checks to read.

Times are seconds from the first picture; the report says them as whole milliseconds and points to a tenth.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from PIL import Image

from sim_mirror.perception.motion.frames import Change, Rect, change, decode, masked
from sim_mirror.perception.motion.timings import FrameTimings
from sim_mirror.perception.motion.tracking import LOST, Place, Tracker

#: Reads of an element's bounds: each read's time, in seconds, and where the element was, in points (None: gone).
Reads = Sequence[tuple[float, Rect | None]]

#: The share of a picture's pixels that must change for it to count as changed: a few pixels' noise does not.
NOISE = 0.0005
#: Changed pictures further apart than this are separate motions.
RUN_GAP_S = 0.25
#: A hold is a hitch past the larger of these: a time, and a number of the capture's usual gaps between pictures.
HITCH_FLOOR_S = 0.05
HITCH_INTERVALS = 2.5
#: The least share of the screen a single-picture change must cover to be a jump.
JUMP_SHARE = 0.01
#: The least step, in points, a region must make in one picture to be a jump, with its steps either side under
#: `JUMP_CALM` of it.
JUMP_PT = 12.0
JUMP_CALM = 0.25


@dataclass(frozen=True)
class Frame:
    """One picture of the screen: when it was taken, in seconds from the capture's start, and its JPEG or PNG."""

    t: float
    data: bytes


@dataclass(frozen=True)
class Gesture:
    """A gesture played while the pictures were taken: its kind, and when it began and ended, in seconds."""

    kind: str
    start: float
    end: float


@dataclass(frozen=True)
class Hold:
    """The screen seen holding still mid-motion: from the changed picture `frame` came after, for `seconds`."""

    frame: int
    t: float
    seconds: float


@dataclass(frozen=True)
class Jump:
    frame: int
    t: float
    share: float
    #: Where it changed, in pixels: left, top, right, bottom.
    box: tuple[int, int, int, int] | None = None


@dataclass(frozen=True)
class MotionRun:
    first: int
    last: int
    start: float
    end: float
    changed: int
    held: int
    longest_hold: float

    @property
    def fps(self) -> float:
        span = self.end - self.start
        return self.changed / span if span > 0 else 0.0


@dataclass
class Region:
    """A named region: its rectangle in points, where its content went, and how its own pixels changed."""

    name: str
    rect: Rect
    #: Each picture's offset from where the content began, in points; None from a picture where it was lost on.
    path: list[tuple[float, float]] = field(default_factory=list)
    #: Each picture's fit, as a mean difference of 255 (`tracking.Place.error`).
    fits: list[float] = field(default_factory=list)
    #: Each picture's share of the region's pixels changed since the one before, at the place it began; 0 for the first.
    shares: list[float] = field(default_factory=list)
    #: Why it was not followed: outside the screen, or too small.
    unfollowed: str = ""
    #: For an element followed by its bounds: the reads it was placed from, and its size in each picture, in points.
    reads: Reads | None = None
    sizes: list[tuple[float, float]] = field(default_factory=list)

    @property
    def lost_at(self) -> int | None:
        return next((index for index, fit in enumerate(self.fits) if fit > LOST), None)

    def axis(self) -> int:
        """The axis it moved along most: 0 across, 1 down."""
        return 0 if self.extent()[0] > self.extent()[1] else 1

    def extent(self) -> tuple[float, float]:
        return (max((abs(x) for x, _ in self.path), default=0.0), max((abs(y) for _, y in self.path), default=0.0))

    def distance(self, index: int) -> float:
        x, y = self.path[index]
        return math.hypot(x, y)


@dataclass
class Motion:
    """A run of pictures, read: what each later picture changed, the motions, and each region."""

    times: list[float]
    size: tuple[int, int]
    #: Pixels per point.
    scale: float
    changes: list[Change]
    gestures: list[Gesture]
    regions: dict[str, Region]
    #: Whether the capture ended because the screen had held still, rather than at its limit.
    settled: bool
    runs: list[MotionRun] = field(default_factory=list)
    holds: list[Hold] = field(default_factory=list)
    jumps: list[Jump] = field(default_factory=list)
    #: What the app itself said of its frames, from each source that said anything.
    timings: list[FrameTimings] = field(default_factory=list)

    @property
    def frames(self) -> int:
        return len(self.times)

    @property
    def duration(self) -> float:
        return self.times[-1] - self.times[0] if self.times else 0.0

    @property
    def interval(self) -> float:
        """The usual time between two pictures: the median gap."""
        gaps = [b - a for a, b in pairwise(self.times)]
        return statistics.median(gaps) if gaps else 0.0

    @property
    def longest_gap(self) -> float:
        return max((b - a for a, b in pairwise(self.times)), default=0.0)

    @property
    def sampled_fps(self) -> float:
        return (self.frames - 1) / self.duration if self.duration > 0 else 0.0

    @property
    def hitch_s(self) -> float:
        return max(HITCH_FLOOR_S, HITCH_INTERVALS * self.interval)

    @property
    def hitches(self) -> list[Hold]:
        return [hold for hold in self.holds if hold.seconds > self.hitch_s]

    @property
    def longest_hold(self) -> float:
        return max((run.longest_hold for run in self.runs), default=0.0)

    @property
    def motion_fps(self) -> float:
        span = sum(run.end - run.start for run in self.runs)
        return sum(run.changed for run in self.runs) / span if span > 0 else 0.0

    def changed(self, index: int) -> bool:
        return index > 0 and self.changes[index].share >= NOISE

    @property
    def last_change(self) -> int | None:
        return next((index for index in range(self.frames - 1, 0, -1) if self.changed(index)), None)

    @property
    def gestures_end(self) -> float:
        return max((gesture.end for gesture in self.gestures), default=self.times[0] if self.times else 0.0)

    def pt(self, pixels: float) -> float:
        return pixels / self.scale


def analyse(
    frames: Iterable[Frame],
    *,
    scale: float = 1.0,
    track: Mapping[str, Rect] | None = None,
    ignore: Sequence[Rect] = (),
    gestures: Sequence[Gesture] = (),
    settled: bool = True,
    views: Mapping[str, Reads] | None = None,
    timings: Sequence[FrameTimings] = (),
) -> Motion:
    """Read a run of pictures. `scale` is the pictures' pixels per point; `track` names regions, and `ignore` lists
    parts left out, each in points. A region named in `views` is an element placed from reads of its bounds rather
    than followed by its pixels. `timings` are carried into the report. Raises `frames.PictureUnreadable` for a
    picture that cannot be decoded, and ValueError for no pictures."""
    views = views or {}
    if scale <= 0:
        raise ValueError("scale is the pictures' pixels per point, above 0")
    left_out = [rect.scaled(scale) for rect in ignore]
    times: list[float] = []
    changes: list[Change] = []
    regions = {name: Region(name, rect) for name, rect in (track or {}).items()}
    trackers: dict[str, Tracker] = {}
    starts: dict[str, tuple[float, float]] = {}
    size: tuple[int, int] = (0, 0)
    previous: Image.Image | None = None
    for frame in frames:
        image = decode(frame.data, size=size if previous is not None else None)
        flat = masked(image, left_out)
        if previous is None:
            size = image.size
            changes.append(Change(0.0, None))
            for name, region in regions.items():
                if name in views:
                    region.reads = views[name]
                    region.shares.append(0.0)
                    continue
                try:
                    trackers[name] = Tracker(image, region.rect.scaled(scale))
                except ValueError:
                    region.unfollowed = "it is outside the screen"
                    continue
                starts[name] = trackers[name].start
                region.path.append((0.0, 0.0))
                region.fits.append(0.0)
                region.shares.append(0.0)
        else:
            changes.append(change(previous, flat))
            half = image.reduce(2) if trackers else None
            for name, tracker in trackers.items():
                region = regions[name]
                place: Place = tracker.follow(image, half)
                x0, y0 = starts[name]
                region.path.append(((place.x - x0) / scale, (place.y - y0) / scale))
                region.fits.append(place.error)
            for region in regions.values():
                if not region.unfollowed and len(region.shares) == len(times):
                    region.shares.append(change(previous, flat, region.rect.scaled(scale)).share)
        times.append(frame.t)
        previous = flat
    if not times:
        raise ValueError("no pictures were taken")
    for region in regions.values():
        if region.reads is not None:
            _place(region, times)
    motion = Motion(times, size, scale, changes, list(gestures), regions, settled, timings=list(timings))
    _read_runs(motion)
    return motion


def _between(reads: Reads, t: float) -> Rect | None:
    """Where the element was at `t`: on a straight line between the reads either side, the nearest read before the
    first or after the last; None once a read before `t` found it gone."""
    before = [read for read in reads if read[0] <= t]
    after = next((read for read in reads if read[0] > t), None)
    if before and before[-1][1] is None:
        return None
    if not before:
        return reads[0][1]
    at, rect = before[-1]
    assert rect is not None
    if after is None:
        return rect
    later_at, later = after
    if later is None:
        return rect
    share = (t - at) / (later_at - at) if later_at > at else 0.0
    return Rect(
        rect.x + (later.x - rect.x) * share,
        rect.y + (later.y - rect.y) * share,
        rect.w + (later.w - rect.w) * share,
        rect.h + (later.h - rect.h) * share,
    )


def _place(region: Region, times: Sequence[float]) -> None:
    """Place an element followed by its bounds in each picture, from its reads: its path from where the first read
    found it, a fit of 0 while it is found and past `LOST` once it is gone, and its size."""
    reads = region.reads or ()
    first = next((rect for _, rect in reads), None) if reads else None
    if first is None:
        region.unfollowed = "it was not read on screen as the capture began" if reads else "its bounds were never read"
        return
    region.rect = first
    last = first
    for t in times:
        now = _between(reads, t)
        if now is None:
            region.path.append(region.path[-1] if region.path else (0.0, 0.0))
            region.fits.append(LOST + 1)
            region.sizes.append((last.w, last.h))
            continue
        last = now
        region.path.append((now.x - first.x, now.y - first.y))
        region.fits.append(0.0)
        region.sizes.append((now.w, now.h))


def _read_runs(motion: Motion) -> None:
    """Find the runs of motion, the holds inside them, and the jumps."""
    changed = [index for index in range(1, motion.frames) if motion.changed(index)]
    groups: list[list[int]] = []
    for index in changed:
        if groups and motion.times[index] - motion.times[groups[-1][-1]] <= RUN_GAP_S:
            groups[-1].append(index)
        else:
            groups.append([index])
    for group in groups:
        holds = [Hold(a, motion.times[a], motion.times[b] - motion.times[a]) for a, b in pairwise(group) if b - a > 1]
        motion.holds.extend(holds)
        first, last = group[0], group[-1]
        motion.runs.append(
            MotionRun(
                first=first,
                last=last,
                start=motion.times[first - 1],
                end=motion.times[last],
                changed=len(group),
                held=(last - first + 1) - len(group),
                longest_hold=max((hold.seconds for hold in holds), default=0.0),
            )
        )
        still_after = last + 1 < motion.frames and not motion.changed(last + 1)
        if len(group) == 1 and still_after and motion.changes[first].share >= JUMP_SHARE:
            motion.jumps.append(
                Jump(first, motion.times[first], motion.changes[first].share, motion.changes[first].box)
            )


def region_jumps(region: Region) -> list[int]:
    """The pictures in which a region's content moved at least `JUMP_PT` points in one step, with its steps either side
    under `JUMP_CALM` of that: a snap from one place to another rather than an animated move."""
    steps = [0.0] + [
        math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(region.path)
    ]  # steps[i] is the move into picture i
    found = []
    for index in range(1, len(steps) - 1):
        step = steps[index]
        if step >= JUMP_PT and steps[index - 1] < JUMP_CALM * step and steps[index + 1] < JUMP_CALM * step:
            found.append(index)
    return found


def monotonic_break(region: Region, axis: int, tolerance: float) -> int | None:
    """The first picture in which a region's content went back, along `axis`, more than `tolerance` points from the
    furthest it had gone in the direction it went furthest; None when it never did."""
    values = [point[axis] for point in region.path]
    peak = max(values, key=abs, default=0.0)
    if abs(peak) <= tolerance:
        return None
    sign = 1.0 if peak > 0 else -1.0
    furthest = -math.inf
    for index, value in enumerate(values):
        furthest = max(furthest, sign * value)
        if sign * value < furthest - tolerance:
            return index
    return None


def overshoot(region: Region, axis: int, tolerance: float) -> float:
    """How far a region's content went past where it came to rest along `axis`, in points: back from its furthest,
    when it rested away from where it began; past where it began, on the other side, when it came back there."""
    values = [point[axis] for point in region.path]
    if not values:
        return 0.0
    peak_at = max(range(len(values)), key=lambda index: abs(values[index]))
    sign = 1.0 if values[peak_at] >= 0 else -1.0
    final = sign * values[-1]
    if final > tolerance:
        return max(0.0, sign * values[peak_at] - final)
    return max(0.0, -min(sign * value for value in values[peak_at:]))


def peak_speed(region: Region, times: Sequence[float]) -> float:
    """A region's fastest step, in points a second."""
    fastest = 0.0
    for index in range(1, len(region.path)):
        span = times[index] - times[index - 1]
        if span > 0:
            (x0, y0), (x1, y1) = region.path[index - 1], region.path[index]
            fastest = max(fastest, math.hypot(x1 - x0, y1 - y0) / span)
    return fastest


def first_change(motion: Motion, after: float, region: Region | None = None) -> int | None:
    """The first picture taken at or after `after` seconds whose screen -- or region -- changed."""
    for index in range(1, motion.frames):
        if motion.times[index] < after:
            continue
        share = motion.changes[index].share if region is None else region.shares[index]
        if share >= NOISE:
            return index
    return None


def ms(seconds: float) -> int:
    return round(seconds * 1000)


def _tenth(value: float) -> float:
    return round(value, 1) + 0.0


def report(motion: Motion) -> dict[str, Any]:
    """The run as a JSON-ready report, times in milliseconds from the first picture and positions in points."""
    t0 = motion.times[0]
    last = motion.last_change
    return {
        "frames": motion.frames,
        "duration_ms": ms(motion.duration),
        "size": list(motion.size),
        "scale": round(motion.scale, 4),
        "sampled_fps": round(motion.sampled_fps, 1),
        "longest_gap_ms": ms(motion.longest_gap),
        "gestures": [
            {"kind": gesture.kind, "start_ms": ms(gesture.start - t0), "end_ms": ms(gesture.end - t0)}
            for gesture in motion.gestures
        ],
        "motion": {
            "runs": [
                {
                    "start_ms": ms(run.start - t0),
                    "end_ms": ms(run.end - t0),
                    "changed": run.changed,
                    "held": run.held,
                    "fps": round(run.fps, 1),
                    "longest_hold_ms": ms(run.longest_hold),
                }
                for run in motion.runs
            ],
            "fps": round(motion.motion_fps, 1),
            "longest_hold_ms": ms(motion.longest_hold),
            "hitch_ms": ms(motion.hitch_s),
            "hitches": [
                {"frame": hold.frame, "at_ms": ms(hold.t - t0), "ms": ms(hold.seconds)} for hold in motion.hitches
            ],
            "jumps": [
                {
                    "frame": jump.frame,
                    "at_ms": ms(jump.t - t0),
                    "changed_pct": round(jump.share * 100, 1),
                    "box": _box_pt(motion, jump.box),
                }
                for jump in motion.jumps
            ],
        },
        "settle": {
            "settled": motion.settled,
            "last_change_ms": None if last is None else ms(motion.times[last] - t0),
            "after_gestures_ms": None
            if last is None or not motion.gestures
            else max(0, ms(motion.times[last] - motion.gestures_end)),
        },
        "regions": {name: _region_report(motion, region) for name, region in motion.regions.items()},
        "timeline": [
            [ms(t - t0), round(found.share * 100, 2)] for t, found in zip(motion.times, motion.changes, strict=True)
        ],
        "timings": [timings.to_json() for timings in motion.timings],
    }


def _box_pt(motion: Motion, box: tuple[int, int, int, int] | None) -> list[float] | None:
    if box is None:
        return None
    left, top, right, bottom = box
    return [
        _tenth(motion.pt(left)),
        _tenth(motion.pt(top)),
        _tenth(motion.pt(right - left)),
        _tenth(motion.pt(bottom - top)),
    ]


def _view_report(motion: Motion, region: Region) -> dict[str, Any]:
    """How an element followed by its bounds was read: how many reads, how far apart, and how much it changed size."""
    reads = region.reads or ()
    gaps = [b[0] - a[0] for a, b in pairwise(reads)]
    width0, height0 = region.sizes[0] if region.sizes else (region.rect.w, region.rect.h)
    resized = max((max(abs(w - width0), abs(h - height0)) for w, h in region.sizes), default=0.0)
    return {
        "followed": "bounds",
        "reads": len(reads),
        "read_every_ms": ms(statistics.median(gaps)) if gaps else None,
        # Placed between reads when there were fewer reads than pictures.
        "interpolated": len(reads) < motion.frames,
        "resized_pt": _tenth(resized),
    }


def _region_report(motion: Motion, region: Region) -> dict[str, Any]:
    rect = region.rect
    said: dict[str, Any] = {"rect": [_tenth(rect.x), _tenth(rect.y), _tenth(rect.w), _tenth(rect.h)]}
    if region.reads is not None:
        said["followed"] = "bounds"
    if region.unfollowed:
        return {**said, "unfollowed": region.unfollowed}
    if region.reads is not None:
        said.update(_view_report(motion, region))
    t0 = motion.times[0]
    axis = region.axis()
    first = first_change(motion, t0, region)
    lost = region.lost_at
    final = region.path[-1]
    return {
        **said,
        "path": [[ms(t - t0), _tenth(x), _tenth(y)] for t, (x, y) in zip(motion.times, region.path, strict=True)],
        "final": [_tenth(final[0]), _tenth(final[1])],
        "extent": [_tenth(value) for value in region.extent()],
        "axis": "xy"[axis],
        "peak_speed_pt_s": round(peak_speed(region, motion.times)),
        "overshoot_pt": _tenth(overshoot(region, axis, 1.0)),
        "monotonic": monotonic_break(region, axis, 1.0) is None,
        "jumps": [{"frame": index, "at_ms": ms(motion.times[index] - t0)} for index in region_jumps(region)],
        "worst_fit": round(max(region.fits), 1),
        "lost_at_ms": None if lost is None else ms(motion.times[lost] - t0),
        "changed_pct_max": round(max(region.shares) * 100, 1),
        "first_change_ms": None if first is None else ms(motion.times[first] - t0),
    }
