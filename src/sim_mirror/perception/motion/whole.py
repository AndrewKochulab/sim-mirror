# SPDX-License-Identifier: Apache-2.0
"""A run of pictures read and checked in one call: what `sim_motion` does once it has its pictures, for a host that
took its own -- from a recording of its own, say -- and wants the same report.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sim_mirror.perception.motion.analysis import Frame, Gesture, analyse, report
from sim_mirror.perception.motion.checks import judge, parse, passed
from sim_mirror.perception.motion.frames import Rect
from sim_mirror.perception.motion.timings import read

#: A rectangle as a host gives one: left, top, width and height, in points.
Box = tuple[float, float, float, float]


def analyse_motion(
    frames: Sequence[tuple[float, bytes]],
    *,
    scale: float = 1.0,
    track: Mapping[str, Box] | None = None,
    ignore: Sequence[Box] = (),
    expect: Sequence[Mapping[str, Any]] = (),
    gestures: Sequence[tuple[str, float, float]] = (),
    settled: bool = True,
    views: Mapping[str, Sequence[tuple[float, Box | None]]] | None = None,
    timings: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """`sim_motion`'s report of a run of pictures, each ``(seconds, JPEG or PNG bytes)`` in the order taken.

    `scale` is the pictures' pixels per point; `track` names regions to follow and `ignore` lists parts to leave out,
    each ``(x, y, w, h)`` in points; `expect` lists checks as `sim_motion` takes them; `gestures` lists
    ``(kind, start, end)`` in the pictures' seconds; `settled` says whether the screen held still at the end.

    `views` names elements placed by reads of their bounds rather than followed by their pixels: each a list of
    ``(seconds, (x, y, w, h) or None)``, None where the element was gone -- a region named in it need not be in
    `track`. `timings` lists what the app itself measured of its frames, each as `seams.FrameTimingSource.end`
    answers, its times from the first picture. Raises ValueError -- for no pictures, a picture that cannot be decoded,
    a malformed check or timings -- saying why.
    """
    placed = {
        name: [(t, None if box is None else Rect(*box)) for t, box in reads] for name, reads in (views or {}).items()
    }
    regions = {name: Rect(*box) for name, box in (track or {}).items()}
    for name, reads in placed.items():
        regions.setdefault(name, next((rect for _, rect in reads if rect is not None), Rect(0, 0, 0, 0)))
    checks = parse(list(expect), list(regions))
    motion = analyse(
        (Frame(t, data) for t, data in frames),
        scale=scale,
        track=regions,
        ignore=[Rect(*box) for box in ignore],
        gestures=[Gesture(kind, start, end) for kind, start, end in gestures],
        settled=settled,
        views=placed,
        timings=[read(said) for said in timings],
    )
    verdicts = judge(motion, checks)
    said = report(motion)
    said["checks"] = [verdict.to_json() for verdict in verdicts]
    said["passed"] = passed(verdicts)
    return said
