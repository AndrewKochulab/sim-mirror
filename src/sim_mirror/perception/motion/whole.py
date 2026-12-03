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
) -> dict[str, Any]:
    """`sim_motion`'s report of a run of pictures, each ``(seconds, JPEG or PNG bytes)`` in the order taken.

    `scale` is the pictures' pixels per point; `track` names regions to follow and `ignore` lists parts to leave out,
    each ``(x, y, w, h)`` in points; `expect` lists checks as `sim_motion` takes them; `gestures` lists
    ``(kind, start, end)`` in the pictures' seconds; `settled` says whether the screen held still at the end. Raises
    ValueError -- for no pictures, a picture that cannot be decoded, or a malformed check -- saying why.
    """
    regions = {name: Rect(*box) for name, box in (track or {}).items()}
    checks = parse(list(expect), list(regions))
    motion = analyse(
        (Frame(t, data) for t, data in frames),
        scale=scale,
        track=regions,
        ignore=[Rect(*box) for box in ignore],
        gestures=[Gesture(kind, start, end) for kind, start, end in gestures],
        settled=settled,
    )
    verdicts = judge(motion, checks)
    said = report(motion)
    said["checks"] = [verdict.to_json() for verdict in verdicts]
    said["passed"] = passed(verdicts)
    return said
