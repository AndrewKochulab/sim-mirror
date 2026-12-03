# SPDX-License-Identifier: Apache-2.0
"""What an agent expects of a run of motion, and whether it held.

Each expectation is an object naming one check, with its options beside it: ``{"max_hitch_ms": 50}``,
``{"moves_with": ["header", "list"], "tolerance_pt": 2}``. Every check is judged **passed**, **failed** -- with the
picture and time where it first failed -- or **not judged**, when the run cannot say: nothing moved, a region was lost,
or the pictures came too far apart to see what the check asks about. A check not judged is never taken for a pass.

`CHECKS` lists them with what each needs; `parse` refuses a malformed list before anything is captured.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from sim_mirror.perception.motion.analysis import (
    NOISE,
    Motion,
    Region,
    first_change,
    monotonic_break,
    ms,
    overshoot,
    region_jumps,
)

#: The most checks one capture may carry.
CHECKS_MAX = 12
#: The fewest pictures a second a jump can be told from a quick animation at: slower, every change is one picture.
JUMP_FPS = 20.0
#: How far, in points, a region may be from where a check wants it by default.
TOLERANCE_PT = 2.0
#: The most milliseconds a timed check may ask about.
MS_MAX = 60_000


class CheckRefused(ValueError):
    """An expectation that is not one: its message says what is wrong with it."""


@dataclass(frozen=True)
class Check:
    """One expectation: which check, its value, and its options."""

    kind: str
    value: Any
    options: Mapping[str, Any] = field(default_factory=dict)

    def said(self) -> dict[str, Any]:
        return {self.kind: self.value, **self.options}


@dataclass(frozen=True)
class Verdict:
    check: Check
    #: True, False, or None for not judged.
    passed: bool | None
    detail: str
    frame: int | None = None
    at_ms: int | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "check": self.check.said(),
            "passed": self.passed,
            "detail": self.detail,
            "frame": self.frame,
            "at_ms": self.at_ms,
        }


# -- parsing -------------------------------------------------------------------------------------------------------

_Value = Callable[[object, frozenset[str]], Any]


def _millis(value: object, names: frozenset[str]) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MS_MAX:
        raise CheckRefused(f"a number of milliseconds from 1 to {MS_MAX}")
    return value


def _fps(value: object, names: frozenset[str]) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 240:
        raise CheckRefused("a number of pictures a second from 1 to 240")
    return value


def _region(value: object, names: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in names:
        known = ", ".join(sorted(names)) or "none: name some in track"
        raise CheckRefused(f"the name of a tracked region ({known})")
    return value


def _pair(value: object, names: frozenset[str]) -> list[str]:
    if not isinstance(value, list) or len(value) != 2 or value[0] == value[1]:
        raise CheckRefused("two different tracked regions' names")
    return [_region(name, names) for name in value]


def _screen_or_region(value: object, names: frozenset[str]) -> bool | str:
    if value is True:
        return True
    return _region(value, names)


def _points(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1000:
        raise CheckRefused("tolerance_pt is a number of points from 0 to 1000")
    return float(value)


def _percent(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
        raise CheckRefused("max_changed_pct is a percentage from 0 to 100")
    return float(value)


#: Each check: what its value is, and the options it takes besides.
CHECKS: dict[str, tuple[_Value, frozenset[str]]] = {
    "max_hitch_ms": (_millis, frozenset()),
    "min_fps": (_fps, frozenset()),
    "settles_within_ms": (_millis, frozenset()),
    "no_jump": (_screen_or_region, frozenset()),
    "responds_within_ms": (_millis, frozenset({"region"})),
    "moves_with": (_pair, frozenset({"tolerance_pt"})),
    "monotonic": (_region, frozenset({"axis", "tolerance_pt"})),
    "returns": (_region, frozenset({"tolerance_pt"})),
    "stays": (_region, frozenset({"tolerance_pt"})),
    "still": (_region, frozenset({"max_changed_pct"})),
}


def _option(name: str, value: object, names: frozenset[str]) -> Any:
    if name == "tolerance_pt":
        return _points(value)
    if name == "max_changed_pct":
        return _percent(value)
    if name == "axis":
        if value not in ("x", "y"):
            raise CheckRefused('axis is "x" or "y"')
        return value
    return _region(value, names)


def parse(expect: object, regions: Sequence[str]) -> list[Check]:
    """The checks a call asks for, `regions` being the names it tracks. Raises `CheckRefused` saying what is wrong."""
    if expect is None:
        return []
    if not isinstance(expect, list) or len(expect) > CHECKS_MAX:
        raise CheckRefused(f"expect is a list of at most {CHECKS_MAX} checks")
    names = frozenset(regions)
    checks = []
    for number, item in enumerate(expect, start=1):
        kinds = [key for key in item if key in CHECKS] if isinstance(item, dict) else []
        if len(kinds) != 1:
            raise CheckRefused(f'check {number} names one of {", ".join(CHECKS)}, as {{"max_hitch_ms": 50}}')
        assert isinstance(item, dict)
        kind = kinds[0]
        read, allowed = CHECKS[kind]
        extra = sorted(set(item) - {kind} - allowed)
        if extra:
            takes = ", ".join(sorted(allowed)) or "no options"
            raise CheckRefused(f"check {number} ({kind}) does not take {', '.join(extra)}; it takes {takes}")
        try:
            value = read(item[kind], names)
            options = {name: _option(name, item[name], names) for name in sorted(allowed) if name in item}
        except CheckRefused as exc:
            raise CheckRefused(f"check {number} ({kind}): {exc}") from None
        checks.append(Check(kind, value, options))
    return checks


# -- judging -------------------------------------------------------------------------------------------------------


def judge(motion: Motion, checks: Sequence[Check]) -> list[Verdict]:
    """Each check, judged against the run."""
    return [_JUDGES[check.kind](motion, check) for check in checks]


def _at(motion: Motion, check: Check, passed: bool, detail: str, frame: int | None = None) -> Verdict:
    at = None if frame is None else ms(motion.times[frame] - motion.times[0])
    return Verdict(check, passed, detail, frame, at)


def _unjudged(check: Check, why: str) -> Verdict:
    return Verdict(check, None, why)


def _resolves(motion: Motion, seconds: float) -> bool:
    """Whether pictures came often enough to see something last `seconds`: at least two of them inside it."""
    return motion.interval * 2 <= seconds


def _max_hitch(motion: Motion, check: Check) -> Verdict:
    limit = check.value / 1000
    if not motion.runs:
        return _unjudged(check, "nothing moved")
    if not _resolves(motion, limit):
        return _unjudged(
            check, f"pictures came {ms(motion.interval)}ms apart: too far apart to see a {check.value}ms hold"
        )
    longest = max(motion.holds, key=lambda hold: hold.seconds, default=None)
    if longest is None or longest.seconds <= limit:
        return _at(motion, check, True, f"longest hold {ms(motion.longest_hold)}ms")
    return _at(motion, check, False, f"held still {ms(longest.seconds)}ms mid-motion", longest.frame)


def _min_fps(motion: Motion, check: Check) -> Verdict:
    if not motion.runs:
        return _unjudged(check, "nothing moved")
    if motion.sampled_fps < check.value * 0.9:
        return _unjudged(check, f"pictures came {motion.sampled_fps:.0f} a second: too few to see {check.value}")
    fps = motion.motion_fps
    slowest = min(motion.runs, key=lambda run: run.fps)
    if fps >= check.value:
        return _at(motion, check, True, f"{fps:.0f} changed pictures a second while moving")
    return _at(motion, check, False, f"{fps:.0f} changed pictures a second while moving", slowest.first)


def _settles(motion: Motion, check: Check) -> Verdict:
    last = motion.last_change
    if not motion.settled:
        return _at(motion, check, False, "still moving when the capture ended", last)
    if last is None:
        return _at(motion, check, True, "nothing moved")
    after = ms(max(0.0, motion.times[last] - motion.gestures_end))
    said = f"settled {after}ms after the last gesture" if motion.gestures else f"settled at {after}ms"
    return _at(motion, check, after <= check.value, said, None if after <= check.value else last)


def _no_jump(motion: Motion, check: Check) -> Verdict:
    if check.value is True:
        if motion.sampled_fps < JUMP_FPS:
            return _unjudged(check, f"pictures came {motion.sampled_fps:.0f} a second: every change looks like a jump")
        if not motion.jumps:
            return _at(motion, check, True, "no single-picture change")
        jump = motion.jumps[0]
        return _at(motion, check, False, f"{jump.share * 100:.1f}% of the screen changed in one picture", jump.frame)
    region = motion.regions[check.value]
    usable = _usable(motion, check, region)
    if isinstance(usable, Verdict):
        return usable
    jumps = region_jumps(region)
    if not jumps:
        return _at(motion, check, True, f"{region.name} never moved in a single step")
    index = jumps[0]
    step = math.dist(region.path[index - 1], region.path[index])
    return _at(motion, check, False, f"{region.name} moved {step:.1f}pt in one picture", index)


def _responds(motion: Motion, check: Check) -> Verdict:
    if not motion.gestures:
        return _unjudged(check, "no gesture was played")
    if not _resolves(motion, check.value / 1000):
        return _unjudged(check, f"pictures came {ms(motion.interval)}ms apart: too far apart to time {check.value}ms")
    start = motion.gestures[0].start
    name = check.options.get("region")
    region = motion.regions[name] if name is not None else None
    if region is not None and region.unfollowed:
        return _unjudged(check, f"{region.name}: {region.unfollowed}")
    index = first_change(motion, start, region)
    what = region.name if region is not None else "the screen"
    if index is None:
        return _at(motion, check, False, f"{what} never changed after the gesture began")
    after = ms(motion.times[index] - start)
    return _at(motion, check, after <= check.value, f"{what} changed {after}ms after the gesture began", index)


def _usable(motion: Motion, check: Check, region: Region) -> Verdict | None:
    """A verdict of not judged for a region that was not followed, or lost; None when it can be judged."""
    if region.unfollowed:
        return _unjudged(check, f"{region.name}: {region.unfollowed}")
    lost = region.lost_at
    if lost is not None:
        at = ms(motion.times[lost] - motion.times[0])
        return Verdict(check, None, f"{region.name} was lost at {at}ms: its content changed past recognising", lost, at)
    return None


def _moves_with(motion: Motion, check: Check) -> Verdict:
    one, other = (motion.regions[name] for name in check.value)
    for region in (one, other):
        usable = _usable(motion, check, region)
        if usable is not None:
            return usable
    tolerance = check.options.get("tolerance_pt", TOLERANCE_PT)
    apart = [math.dist(a, b) for a, b in zip(one.path, other.path, strict=True)]
    if max(max(one.extent()), max(other.extent())) <= tolerance:
        return _unjudged(check, f"neither {one.name} nor {other.name} moved more than {tolerance:g}pt")
    worst = max(range(len(apart)), key=lambda index: apart[index])
    first = next((index for index, gap in enumerate(apart) if gap > tolerance), None)
    if first is None:
        return _at(motion, check, True, f"{one.name} and {other.name} stayed within {apart[worst]:.1f}pt of each other")
    return _at(
        motion,
        check,
        False,
        f"{one.name} and {other.name} moved {apart[first]:.1f}pt apart (up to {apart[worst]:.1f}pt)",
        first,
    )


def _monotonic(motion: Motion, check: Check) -> Verdict:
    region = motion.regions[check.value]
    usable = _usable(motion, check, region)
    if usable is not None:
        return usable
    axis = {"x": 0, "y": 1}.get(check.options.get("axis", ""), region.axis())
    tolerance = check.options.get("tolerance_pt", 1.0)
    broke = monotonic_break(region, axis, tolerance)
    name = "xy"[axis]
    if broke is None:
        return _at(motion, check, True, f"{region.name} kept one direction along {name}")
    back = region.path[broke][axis]
    return _at(motion, check, False, f"{region.name} turned back along {name}, to {back:+.1f}pt", broke)


def _returns(motion: Motion, check: Check) -> Verdict:
    region = motion.regions[check.value]
    usable = _usable(motion, check, region)
    if usable is not None:
        return usable
    tolerance = check.options.get("tolerance_pt", TOLERANCE_PT)
    away = region.distance(len(region.path) - 1)
    furthest = max(region.extent())
    past = overshoot(region, region.axis(), 1.0)
    said = f"went out {furthest:.1f}pt and ended {away:.1f}pt from where it began (overshoot {past:.1f}pt)"
    return _at(
        motion, check, away <= tolerance, f"{region.name} {said}", None if away <= tolerance else len(region.path) - 1
    )


def _stays(motion: Motion, check: Check) -> Verdict:
    region = motion.regions[check.value]
    usable = _usable(motion, check, region)
    if usable is not None:
        return usable
    tolerance = check.options.get("tolerance_pt", 1.0)
    first = next((index for index in range(len(region.path)) if region.distance(index) > tolerance), None)
    if first is None:
        return _at(motion, check, True, f"{region.name} stayed within {tolerance:g}pt of where it began")
    return _at(motion, check, False, f"{region.name} moved {region.distance(first):.1f}pt from where it began", first)


def _still(motion: Motion, check: Check) -> Verdict:
    region = motion.regions[check.value]
    if region.unfollowed:
        return _unjudged(check, f"{region.name}: {region.unfollowed}")
    limit = check.options.get("max_changed_pct", NOISE * 100) / 100
    first = next((index for index, share in enumerate(region.shares) if share > limit), None)
    most = max(region.shares)
    if first is None:
        return _at(motion, check, True, f"{region.name} held still (at most {most * 100:.1f}% of it changed)")
    share = region.shares[first]
    return _at(motion, check, False, f"{share * 100:.1f}% of {region.name} changed in one picture", first)


_JUDGES: dict[str, Callable[[Motion, Check], Verdict]] = {
    "max_hitch_ms": _max_hitch,
    "min_fps": _min_fps,
    "settles_within_ms": _settles,
    "no_jump": _no_jump,
    "responds_within_ms": _responds,
    "moves_with": _moves_with,
    "monotonic": _monotonic,
    "returns": _returns,
    "stays": _stays,
    "still": _still,
}


def passed(verdicts: Sequence[Verdict]) -> bool | None:
    """True when every check passed, False when any failed or was not judged; None when there were none."""
    if not verdicts:
        return None
    return all(verdict.passed is True for verdict in verdicts)
