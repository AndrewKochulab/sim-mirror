# SPDX-License-Identifier: Apache-2.0
"""What the app itself says of its frames while motion was captured: how many it drew, how many were janky, how long
each took, and -- from a page in a web view -- its long tasks and layout shifts.

Pictures of the screen say what moved; they cannot say a frame took 40 ms to draw when the screen happened to be
pictured either side of it. Frame timings come from the app's side instead, and each source says what it knows:

* **Android** -- ``dumpsys gfxinfo <package> framestats`` (`connectors.android.gfxinfo`): frames rendered, janky
  frames, the 50th to 99th percentile frame times, missed vsyncs, and each recent frame's own time.
* **A host** -- whatever measures inside the app pushes them through `seams.FrameTimingSource`, or passes them to
  `analyse_motion`, as a mapping (`read`): a page's requestAnimationFrame intervals, long tasks, layout shifts.
* **A web view's page**, through its inspector (`web.frames`): its requestAnimationFrame intervals, and the long tasks
  and layout shifts its engine reports -- WebKit reports neither, and says so (`unmeasured`).

An iOS simulator has no source of its own: Instruments' Animation Hitches and SwiftUI instruments refuse the
simulator (``Hitches is not supported on this platform``), so its frames are known only from a host.

All of it is pure. Times are seconds from the capture's first picture, as `analysis` keeps them.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

#: The percentiles a source may give, by the name a report uses.
PERCENTILES = ("p50", "p90", "p95", "p99")
#: The most entries of each list a host may give, and the longest name of its source.
ENTRIES_MAX = 10_000
SOURCE_MAX = 40
#: What a source may say it could not measure, so a check of it is not judged rather than passed on nothing.
UNMEASURABLE = ("long_tasks", "layout_shifts")


@dataclass(frozen=True)
class FrameTimings:
    """One source's account of the app's frames over a capture."""

    source: str
    app: str = ""
    #: Frames drawn, and of them janky ones: each as the source counts them.
    frames: int | None = None
    janky: int | None = None
    #: Each frame's time to draw, in milliseconds, in the order drawn, where the source lists them.
    frame_ms: tuple[float, ...] = ()
    #: The source's own percentiles, in milliseconds, by `PERCENTILES` name.
    percentiles: Mapping[str, float] = field(default_factory=dict)
    missed_vsync: int | None = None
    #: Long tasks, as ``(seconds, milliseconds)``: when each began and how long it ran.
    long_tasks: tuple[tuple[float, float], ...] = ()
    #: Layout shifts, as ``(seconds, score)``: when each was seen and how much it moved, as the source scores it.
    layout_shifts: tuple[tuple[float, float], ...] = ()
    #: What the source wants said about what it measured.
    note: str = ""
    #: False for a source that could not be read at all: its note says why, and nothing else it holds is measured.
    measured: bool = True
    #: What of `UNMEASURABLE` the source could not see -- a page whose engine reports no long tasks -- so none of it is
    #: not the same as none seen.
    unmeasured: frozenset[str] = frozenset()

    def sees(self, what: str) -> bool:
        """Whether the source measured `what` (one of `UNMEASURABLE`): it was read, and did not say it could not."""
        return self.measured and what not in self.unmeasured

    @property
    def jank_pct(self) -> float | None:
        if self.frames is None or self.janky is None:
            return None
        return 100.0 * self.janky / self.frames if self.frames else 0.0

    @property
    def max_frame_ms(self) -> float | None:
        if self.frame_ms:
            return max(self.frame_ms)
        return self.percentiles.get("p99")

    def percentile(self, name: str) -> float | None:
        if name in self.percentiles:
            return self.percentiles[name]
        if not self.frame_ms:
            return None
        return percentile(self.frame_ms, float(name[1:]))

    def to_json(self) -> dict[str, Any]:
        jank = self.jank_pct
        longest = self.max_frame_ms
        return {
            "source": self.source,
            "app": self.app,
            "frames": self.frames,
            "janky_frames": self.janky,
            "jank_pct": None if jank is None else round(jank, 2),
            "frame_ms": {
                **{name: _round(self.percentile(name)) for name in PERCENTILES},
                "max": _round(longest),
            },
            "missed_vsync": self.missed_vsync,
            "long_tasks": [{"at_ms": round(at * 1000), "ms": _round(ms)} for at, ms in self.long_tasks],
            "layout_shifts": [
                {"at_ms": round(at * 1000), "score": round(score, 4)} for at, score in self.layout_shifts
            ],
            "note": self.note,
            "measured": self.measured,
            "unmeasured": sorted(self.unmeasured),
        }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def percentile(values: Sequence[float], at: float) -> float:
    """The `at`-th percentile of `values`, by nearest rank."""
    ordered = sorted(values)
    rank = max(1, math.ceil(at / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def shifted(timings: FrameTimings, by: float) -> FrameTimings:
    """The same timings with every time moved `by` seconds: from when its source began measuring to the first
    picture's clock."""
    if not by:
        return timings
    return FrameTimings(
        source=timings.source,
        app=timings.app,
        frames=timings.frames,
        janky=timings.janky,
        frame_ms=timings.frame_ms,
        percentiles=timings.percentiles,
        missed_vsync=timings.missed_vsync,
        long_tasks=tuple((at + by, ms) for at, ms in timings.long_tasks),
        layout_shifts=tuple((at + by, score) for at, score in timings.layout_shifts),
        note=timings.note,
        measured=timings.measured,
        unmeasured=timings.unmeasured,
    )


# -- reading a host's ------------------------------------------------------------------------------------------------


def _count(value: object, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} is a whole number from 0")
    return value


def _number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} is a number from 0")
    return float(value)


def _entries(value: object, name: str, key: str) -> tuple[tuple[float, float], ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > ENTRIES_MAX:
        raise ValueError(f'{name} is a list of at most {ENTRIES_MAX} {{"at_ms": …, "{key}": …}}')
    found = []
    for entry in value:
        if not isinstance(entry, dict):
            raise ValueError(f'each of {name} is {{"at_ms": …, "{key}": …}}')
        found.append((_number(entry.get("at_ms"), f"{name}' at_ms") / 1000, _number(entry.get(key), f"{name}' {key}")))
    return tuple(found)


def read(said: Mapping[str, Any], *, source: str = "host") -> FrameTimings:
    """A host's timings, as it gives them: ``source``, ``app``, ``frames``, ``janky_frames``, ``frame_ms`` (each
    frame's time), ``missed_vsync``, ``long_tasks`` and ``layout_shifts`` (each ``{"at_ms", "ms"}`` and ``{"at_ms",
    "score"}``, from when it began measuring), and ``note`` -- each optional. Raises ValueError saying what is wrong."""
    if not isinstance(said, Mapping):
        raise ValueError("frame timings are an object")
    known = {
        "source",
        "app",
        "frames",
        "janky_frames",
        "frame_ms",
        "missed_vsync",
        "long_tasks",
        "layout_shifts",
        "note",
        "unmeasured",
    }
    extra = sorted(set(said) - known)
    if extra:
        raise ValueError(f"frame timings do not take {', '.join(extra)}; they take {', '.join(sorted(known))}")
    named = said.get("source", source)
    if not isinstance(named, str) or not 0 < len(named) <= SOURCE_MAX:
        raise ValueError(f"source is a name of 1 to {SOURCE_MAX} characters")
    frame_ms = said.get("frame_ms") or []
    if not isinstance(frame_ms, list) or len(frame_ms) > ENTRIES_MAX:
        raise ValueError(f"frame_ms is a list of at most {ENTRIES_MAX} milliseconds")
    times = tuple(_number(value, "frame_ms") for value in frame_ms)
    frames, janky = _count(said.get("frames"), "frames"), _count(said.get("janky_frames"), "janky_frames")
    if frames is None and times:
        frames = len(times)
    if janky is not None and frames is not None and janky > frames:
        raise ValueError("janky_frames is at most frames")
    app, note = said.get("app", ""), said.get("note", "")
    if not isinstance(app, str) or not isinstance(note, str):
        raise ValueError("app and note are text")
    unmeasured = said.get("unmeasured") or []
    if not isinstance(unmeasured, list) or any(what not in UNMEASURABLE for what in unmeasured):
        raise ValueError(f"unmeasured lists what the source could not see: of {', '.join(UNMEASURABLE)}")
    return FrameTimings(
        source=named,
        app=app[:200],
        frames=frames,
        janky=janky,
        frame_ms=times,
        missed_vsync=_count(said.get("missed_vsync"), "missed_vsync"),
        long_tasks=_entries(said.get("long_tasks"), "long_tasks", "ms"),
        layout_shifts=_entries(said.get("layout_shifts"), "layout_shifts", "score"),
        note=note[:300],
        unmeasured=frozenset(unmeasured),
    )
