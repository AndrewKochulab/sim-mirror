# SPDX-License-Identifier: Apache-2.0
"""What an agent expects of a run of motion, refused when malformed, and judged passed, failed with where, or not
judged when the run cannot say."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from sim_mirror.perception.motion.analysis import Change, Gesture, Motion, Region, _box_pt
from sim_mirror.perception.motion.checks import CHECKS_MAX, Check, CheckRefused, judge, parse, passed
from sim_mirror.perception.motion.frames import Rect
from sim_mirror.perception.motion.tracking import LOST

STEP = 1 / 60
NAMES = ["header", "list", "bar"]


def run(
    shares: Sequence[float],
    paths: dict[str, Sequence[tuple[float, float]]] | None = None,
    *,
    region_shares: dict[str, Sequence[float]] | None = None,
    step: float = STEP,
    gestures: Sequence[Gesture] = (),
    settled: bool = True,
    lost: dict[str, int] | None = None,
    unfollowed: Sequence[str] = (),
) -> Motion:
    """A run read already: each picture's changed share, and each region's path and shares."""
    count = len(shares)
    regions = {}
    for name in NAMES:
        path = list((paths or {}).get(name, [(0.0, 0.0)] * count))
        fits = [0.0] * count
        if lost and name in lost:
            fits[lost[name]] = LOST + 1
        own = list((region_shares or {}).get(name, [0.0] * count))
        region = Region(name, Rect(0, 0, 10, 10), path=path, fits=fits, shares=own)
        if name in unfollowed:
            region = Region(name, Rect(0, 900, 10, 10), unfollowed="it is outside the screen")
        regions[name] = region
    motion = Motion(
        times=[n * step for n in range(count)],
        size=(100, 200),
        scale=1.0,
        changes=[Change(share, None) for share in shares],
        gestures=list(gestures),
        regions=regions,
        settled=settled,
    )
    from sim_mirror.perception.motion.analysis import _read_runs

    _read_runs(motion)
    return motion


def verdict(motion: Motion, check: dict[str, Any]) -> tuple[bool | None, str, int | None]:
    found = judge(motion, parse([check], NAMES))[0]
    return found.passed, found.detail, found.frame


MOVING = [0.0] + [0.05] * 10 + [0.0] * 5
HELD = [0.0] + [0.05] * 3 + [0.0] * 4 + [0.05] * 3 + [0.0] * 5


# -- parsing -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("expect", "message"),
    [
        ({"max_hitch_ms": 50}, "expect is a list of at most"),
        ([{}] * (CHECKS_MAX + 1), "expect is a list of at most"),
        (["max_hitch_ms"], "check 1 names one of"),
        ([{"max_hitch_ms": 50, "min_fps": 50}], "check 1 names one of"),
        ([{"max_hitch_ms": 50, "region": "bar"}], "check 1 (max_hitch_ms) does not take region; it takes no options"),
        ([{"max_hitch_ms": 0}], "a number of milliseconds"),
        ([{"max_hitch_ms": True}], "a number of milliseconds"),
        ([{"min_fps": 500}], "a number of pictures a second"),
        ([{"still": "footer"}], "the name of a tracked region (bar, header, list)"),
        ([{"moves_with": ["header", "header"]}], "two different tracked regions"),
        ([{"moves_with": "header"}], "two different tracked regions"),
        ([{"no_jump": False}], "the name of a tracked region"),
        ([{"returns": "header", "tolerance_pt": -1}], "tolerance_pt is a number of points"),
        ([{"still": "bar", "max_changed_pct": 101}], "max_changed_pct is a percentage"),
        ([{"monotonic": "list", "axis": "z"}], 'axis is "x" or "y"'),
        ([{"responds_within_ms": 100, "region": "nope"}], "the name of a tracked region"),
    ],
)
def test_a_malformed_expectation_is_refused_saying_what_is_wrong(expect: object, message: str) -> None:
    with pytest.raises(CheckRefused, match=message.replace("(", r"\(").replace(")", r"\)")):
        parse(expect, NAMES)


def test_a_check_with_no_tracked_regions_says_to_name_some() -> None:
    with pytest.raises(CheckRefused, match="none: name some in track"):
        parse([{"stays": "bar"}], [])


def test_checks_are_parsed_with_their_options_and_said_back() -> None:
    checks = parse(
        [{"moves_with": ["header", "list"], "tolerance_pt": 3}, {"monotonic": "list", "axis": "y"}, {"no_jump": True}],
        NAMES,
    )
    assert checks[0] == Check("moves_with", ["header", "list"], {"tolerance_pt": 3.0})
    assert checks[0].said() == {"moves_with": ["header", "list"], "tolerance_pt": 3.0}
    assert parse(None, NAMES) == []


def test_passed_is_every_check_passed_and_none_for_no_checks() -> None:
    motion = run(MOVING)
    assert passed([]) is None
    assert passed(judge(motion, parse([{"max_hitch_ms": 50}], NAMES))) is True
    assert passed(judge(motion, parse([{"max_hitch_ms": 50}, {"responds_within_ms": 50}], NAMES))) is False


# -- judging -------------------------------------------------------------------------------------------------------


def test_hitches() -> None:
    assert verdict(run(MOVING), {"max_hitch_ms": 50}) == (True, "longest hold 0ms", None)
    assert verdict(run(HELD), {"max_hitch_ms": 50}) == (False, "held still 83ms mid-motion", 3)
    assert verdict(run([0.0] * 5), {"max_hitch_ms": 50})[:2] == (None, "nothing moved")
    slow = verdict(run(MOVING, step=0.1), {"max_hitch_ms": 50})
    assert slow[0] is None and "too far apart to see a 50ms hold" in slow[1]


def test_pace() -> None:
    assert verdict(run(MOVING), {"min_fps": 50})[:2] == (True, "60 changed pictures a second while moving")
    assert verdict(run(HELD), {"min_fps": 50})[:2] == (False, "36 changed pictures a second while moving")
    assert verdict(run([0.0] * 5), {"min_fps": 50})[0] is None
    assert "too few to see 50" in verdict(run(MOVING, step=0.05), {"min_fps": 50})[1]


def test_settling() -> None:
    swipe = [Gesture("swipe", 0.0, 0.1)]
    assert verdict(run(MOVING, gestures=swipe), {"settles_within_ms": 200}) == (
        True,
        "settled 67ms after the last gesture",
        None,
    )
    assert verdict(run(MOVING, gestures=swipe), {"settles_within_ms": 50})[2] == 10
    assert verdict(run(MOVING), {"settles_within_ms": 500})[1] == "settled at 167ms"
    assert verdict(run([0.0] * 3), {"settles_within_ms": 500})[:2] == (True, "nothing moved")
    assert verdict(run(MOVING, settled=False), {"settles_within_ms": 500})[:2] == (
        False,
        "still moving when the capture ended",
    )


def test_jumps_of_the_screen_and_of_a_region() -> None:
    jumped = run([0.0, 0.0, 0.2, 0.0, 0.0])
    assert verdict(jumped, {"no_jump": True}) == (False, "20.0% of the screen changed in one picture", 2)
    assert verdict(run(MOVING), {"no_jump": True})[:2] == (True, "no single-picture change")
    assert verdict(run(MOVING, step=0.1), {"no_jump": True})[0] is None
    snap = {"header": [(0, 0), (0, 0), (0, 20), (0, 20), (0, 20)]}
    assert verdict(run([0.0] * 5, snap), {"no_jump": "header"}) == (False, "header moved 20.0pt in one picture", 2)
    assert verdict(run([0.0] * 5), {"no_jump": "header"})[:2] == (True, "header never moved in a single step")
    assert verdict(run([0.0] * 5, unfollowed=["header"]), {"no_jump": "header"})[0] is None


def test_responding_to_a_touch() -> None:
    press = [Gesture("long_press", 2 * STEP, 0.5)]
    shares = [0.0, 0.0, 0.0, 0.0, 0.01, 0.0]
    assert verdict(run(shares, gestures=press), {"responds_within_ms": 50}) == (
        True,
        "the screen changed 33ms after the gesture began",
        4,
    )
    late = [0.0, 0.0, 0.0, 0.0, 0.0, 0.01]
    assert verdict(run(late, gestures=press), {"responds_within_ms": 40}) == (
        False,
        "the screen changed 50ms after the gesture began",
        5,
    )
    bar = {"bar": [0.0, 0.0, 0.0, 0.0, 0.0, 0.3]}
    assert (
        "bar changed 50ms"
        in verdict(run(shares, region_shares=bar, gestures=press), {"responds_within_ms": 100, "region": "bar"})[1]
    )
    assert verdict(run([0.0] * 6, gestures=press), {"responds_within_ms": 100})[:2] == (
        False,
        "the screen never changed after the gesture began",
    )
    assert verdict(run(shares), {"responds_within_ms": 100})[:2] == (None, "no gesture was played")
    assert verdict(run(shares, gestures=press, step=0.1), {"responds_within_ms": 100})[0] is None
    assert (
        verdict(run(shares, gestures=press, unfollowed=["bar"]), {"responds_within_ms": 100, "region": "bar"})[0]
        is None
    )


PULL = [(0.0, 0.0), (0.0, 10.0), (0.0, 20.0), (0.0, 10.0), (0.0, 0.0)]


def test_moving_together() -> None:
    together = run([0.0] * 5, {"header": PULL, "list": PULL})
    assert verdict(together, {"moves_with": ["header", "list"]})[:2] == (
        True,
        "header and list stayed within 0.0pt of each other",
    )
    behind = run([0.0] * 5, {"header": [(x, y / 2) for x, y in PULL], "list": PULL})
    assert verdict(behind, {"moves_with": ["header", "list"], "tolerance_pt": 4}) == (
        False,
        "header and list moved 5.0pt apart (up to 10.0pt)",
        1,
    )
    assert verdict(run([0.0] * 5), {"moves_with": ["header", "list"]})[0] is None
    assert verdict(run([0.0] * 5, {"list": PULL}, lost={"header": 2}), {"moves_with": ["header", "list"]})[:2] == (
        None,
        "header was lost at 33ms: its content changed past recognising",
    )
    assert verdict(run([0.0] * 5, {"header": PULL}, lost={"list": 3}), {"moves_with": ["header", "list"]})[0] is None


def test_one_direction() -> None:
    assert verdict(run([0.0] * 5, {"list": PULL}), {"monotonic": "list"}) == (
        False,
        "list turned back along y, to +10.0pt",
        3,
    )
    ahead = [(0.0, 0.0), (0.0, 10.0), (0.0, 20.0), (0.0, 20.0), (0.0, 20.0)]
    assert verdict(run([0.0] * 5, {"list": ahead}), {"monotonic": "list", "axis": "y"})[:2] == (
        True,
        "list kept one direction along y",
    )
    assert verdict(run([0.0] * 5, {"list": ahead}), {"monotonic": "list", "axis": "x"})[1].endswith("along x")
    assert verdict(run([0.0] * 5, unfollowed=["list"]), {"monotonic": "list"})[0] is None


def test_coming_back() -> None:
    assert verdict(run([0.0] * 5, {"header": PULL}), {"returns": "header"})[:2] == (
        True,
        "header went out 20.0pt and ended 0.0pt from where it began (overshoot 0.0pt)",
    )
    stuck = [(0.0, 0.0), (0.0, 10.0), (0.0, 20.0), (0.0, 14.0), (0.0, 14.0)]
    assert verdict(run([0.0] * 5, {"header": stuck}), {"returns": "header", "tolerance_pt": 2})[2] == 4
    assert verdict(run([0.0] * 5, unfollowed=["header"]), {"returns": "header"})[0] is None


def test_staying_put() -> None:
    assert verdict(run([0.0] * 5), {"stays": "bar"})[:2] == (True, "bar stayed within 1pt of where it began")
    nudged = [(0.0, 0.0), (0.0, 0.5), (0.0, 3.0), (0.0, 3.0), (0.0, 3.0)]
    assert verdict(run([0.0] * 5, {"bar": nudged}), {"stays": "bar"}) == (
        False,
        "bar moved 3.0pt from where it began",
        2,
    )
    assert verdict(run([0.0] * 5, unfollowed=["bar"]), {"stays": "bar"})[0] is None


def test_holding_still() -> None:
    assert verdict(run([0.0] * 4), {"still": "bar"})[:2] == (True, "bar held still (at most 0.0% of it changed)")
    reopened = {"bar": [0.0, 0.0, 0.004, 0.3]}
    assert verdict(run([0.0] * 4, region_shares=reopened), {"still": "bar", "max_changed_pct": 1}) == (
        False,
        "30.0% of bar changed in one picture",
        3,
    )
    assert verdict(run([0.0] * 4, unfollowed=["bar"]), {"still": "bar"})[0] is None


def test_a_verdict_is_said_as_json() -> None:
    found = judge(run(HELD), parse([{"max_hitch_ms": 50}], NAMES))[0]
    assert found.to_json() == {
        "check": {"max_hitch_ms": 50},
        "passed": False,
        "detail": "held still 83ms mid-motion",
        "frame": 3,
        "at_ms": 50,
    }


def test_a_jump_with_no_box_says_none() -> None:
    assert _box_pt(run([0.0]), None) is None
