# SPDX-License-Identifier: Apache-2.0
"""An Android app's own frame timings, from ``dumpsys gfxinfo``: what `sim_motion` reports beside its pictures.

``dumpsys gfxinfo <package> reset`` clears the app's frame statistics before a capture's steps, and ``dumpsys gfxinfo
<package> framestats`` after them says what was drawn since: frames rendered, janky frames, the 50th to 99th percentile
frame times, missed vsyncs -- and, between ``---PROFILEDATA---`` lines, each recent frame's timestamps (the last 120 at
most), from which each frame's own time is ``FrameCompleted - IntendedVsync``. A row whose ``Flags`` are not 0 is a
frame Android itself leaves out of its counts -- the first after a window appears, one drawn for a resize -- and is
left out here too. This is the app's own account: finer than pictures adb takes every 0.2 s.
"""

from __future__ import annotations

import re

from sim_mirror.perception.motion.timings import FrameTimings

SOURCE = "android-gfxinfo"
PROFILE = "---PROFILEDATA---"
_TOTAL = re.compile(r"^\s*Total frames rendered:\s*(\d+)", re.MULTILINE)
_JANKY = re.compile(r"^\s*Janky frames:\s*(\d+)", re.MULTILINE)
_PERCENTILE = re.compile(r"^\s*(50|90|95|99)th percentile:\s*([\d.]+)\s*ms", re.MULTILINE)
_MISSED = re.compile(r"^\s*Number Missed Vsync:\s*(\d+)", re.MULTILINE)
#: A nanosecond timestamp's milliseconds.
NS_PER_MS = 1_000_000


def reset_command(package: str) -> list[str]:
    return ["dumpsys", "gfxinfo", package, "reset"]


def framestats_command(package: str) -> list[str]:
    return ["dumpsys", "gfxinfo", package, "framestats"]


def _first(pattern: re.Pattern[str], text: str) -> int | None:
    found = pattern.search(text)
    return int(found.group(1)) if found else None


def frame_times(text: str) -> list[float]:
    """Each frame's time to draw, in milliseconds, from every ``PROFILEDATA`` block: rows with no flags only."""
    times: list[float] = []
    blocks = text.split(PROFILE)
    # The blocks between markers are the odd ones: header line, then a row per frame.
    for block in blocks[1::2]:
        lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
        if not lines:
            continue
        header = [name.strip() for name in lines[0].split(",")]
        try:
            flags, intended, completed = (header.index(name) for name in ("Flags", "IntendedVsync", "FrameCompleted"))
        except ValueError:
            continue
        for row in lines[1:]:
            cells = row.split(",")
            try:
                if int(cells[flags]) != 0:
                    continue
                took = (int(cells[completed]) - int(cells[intended])) / NS_PER_MS
            except (IndexError, ValueError):
                continue
            if took > 0:
                times.append(took)
    return times


def parse(text: str, package: str) -> FrameTimings:
    """What ``dumpsys gfxinfo <package> framestats`` said. An app that drew nothing says so in its note."""
    frames = _first(_TOTAL, text)
    percentiles = {f"p{rank}": float(value) for rank, value in _PERCENTILE.findall(text)}
    note = ""
    if frames is None:
        note = "the app reported no frame statistics: it is not running, or draws without Android's renderer"
    elif frames == 0:
        note = "the app drew no frames while the steps played"
    return FrameTimings(
        source=SOURCE,
        app=package,
        frames=frames,
        janky=_first(_JANKY, text),
        frame_ms=tuple(frame_times(text)),
        percentiles=percentiles,
        missed_vsync=_first(_MISSED, text),
        note=note,
    )


_FOCUS = re.compile(r"mCurrentFocus=Window\{[^ ]+ [^ ]+ ([A-Za-z0-9_.]+)/")
_RESUMED = re.compile(r"(?:mResumedActivity|topResumedActivity)[=:].*? ([A-Za-z0-9_.]+)/")


def foreground(dumpsys_window: str) -> str | None:
    """The package of the app in front, from ``dumpsys window`` or ``dumpsys activity activities``; None when it
    names none."""
    found = _FOCUS.search(dumpsys_window) or _RESUMED.search(dumpsys_window)
    return found.group(1) if found else None
