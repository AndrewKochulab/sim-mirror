# SPDX-License-Identifier: Apache-2.0
"""What an app says of its own frames: counted, put in percentiles, moved onto the pictures' clock, and a host's
account read and refused when malformed."""

from __future__ import annotations

from typing import Any

import pytest

from sim_mirror.perception.motion.timings import ENTRIES_MAX, FrameTimings, percentile, read, shifted


def test_jank_is_a_share_of_the_frames_drawn_and_unknown_without_both_counts() -> None:
    assert FrameTimings("host", frames=50, janky=5).jank_pct == 10.0
    assert FrameTimings("host", frames=0, janky=0).jank_pct == 0.0
    assert FrameTimings("host", frames=10).jank_pct is None
    assert FrameTimings("host", janky=1).jank_pct is None


def test_the_longest_frame_is_the_longest_listed_else_the_99th_percentile() -> None:
    assert FrameTimings("host", frame_ms=(10.0, 30.0, 20.0)).max_frame_ms == 30.0
    assert FrameTimings("host", percentiles={"p99": 42.0}).max_frame_ms == 42.0
    assert FrameTimings("host").max_frame_ms is None


def test_a_percentile_is_the_source_s_own_else_worked_out_from_its_frames() -> None:
    timings = FrameTimings("host", frame_ms=tuple(float(n) for n in range(1, 101)), percentiles={"p50": 7.0})
    assert timings.percentile("p50") == 7.0
    assert timings.percentile("p90") == 90.0
    assert FrameTimings("host").percentile("p90") is None
    assert percentile([5.0], 0) == 5.0 and percentile([1.0, 2.0], 100) == 2.0


def test_to_json_says_everything_rounded() -> None:
    timings = FrameTimings(
        "web",
        app="page",
        frames=3,
        janky=1,
        frame_ms=(16.666, 16.7, 50.123),
        missed_vsync=2,
        long_tasks=((0.1234, 60.555),),
        layout_shifts=((0.5, 0.123456),),
        note="seen",
    )
    assert timings.to_json() == {
        "source": "web",
        "app": "page",
        "frames": 3,
        "janky_frames": 1,
        "jank_pct": 33.33,
        "frame_ms": {"p50": 16.7, "p90": 50.12, "p95": 50.12, "p99": 50.12, "max": 50.12},
        "missed_vsync": 2,
        "long_tasks": [{"at_ms": 123, "ms": 60.55}],
        "layout_shifts": [{"at_ms": 500, "score": 0.1235}],
        "note": "seen",
        "measured": True,
        "unmeasured": [],
    }
    empty = FrameTimings("host", measured=False).to_json()
    assert empty["jank_pct"] is None and empty["frame_ms"]["max"] is None and empty["measured"] is False


def test_shifting_moves_every_time_and_nothing_else() -> None:
    timings = FrameTimings("web", frames=2, long_tasks=((0.1, 60.0),), layout_shifts=((0.2, 0.1),))
    assert shifted(timings, 0.0) is timings
    moved = shifted(timings, 0.5)
    assert moved.long_tasks == ((0.6, 60.0),) and moved.layout_shifts == ((0.7, 0.1),) and moved.frames == 2
    blind = FrameTimings("web", unmeasured=frozenset({"long_tasks"}))
    assert shifted(blind, 0.5).unmeasured == blind.unmeasured


def test_a_source_says_what_it_could_not_see() -> None:
    said = read({"source": "web", "frame_ms": [16.7], "unmeasured": ["long_tasks", "layout_shifts"]})
    assert said.unmeasured == {"long_tasks", "layout_shifts"} and said.to_json()["unmeasured"] == [
        "layout_shifts",
        "long_tasks",
    ]
    assert not said.sees("long_tasks") and FrameTimings("host").sees("long_tasks")
    assert not FrameTimings("host", measured=False).sees("layout_shifts")
    for wrong in ("long_tasks", ["frames"], [1]):
        with pytest.raises(ValueError, match="unmeasured lists"):
            read({"unmeasured": wrong})


def test_a_host_s_account_is_read() -> None:
    found = read(
        {
            "source": "web",
            "app": "a" * 300,
            "frame_ms": [16, 16.5, 40],
            "janky_frames": 1,
            "missed_vsync": 0,
            "long_tasks": [{"at_ms": 100, "ms": 70}],
            "layout_shifts": [{"at_ms": 250, "score": 0.05}],
            "note": "n" * 400,
        }
    )
    assert found.source == "web" and found.frames == 3 and found.janky == 1 and found.frame_ms == (16.0, 16.5, 40.0)
    assert found.long_tasks == ((0.1, 70.0),) and found.layout_shifts == ((0.25, 0.05),)
    assert len(found.app) == 200 and len(found.note) == 300 and found.missed_vsync == 0
    bare = read({}, source="hosted")
    assert bare.source == "hosted" and bare.frames is None and bare.frame_ms == () and bare.long_tasks == ()
    assert read({"frames": 10, "frame_ms": [1]}).frames == 10


@pytest.mark.parametrize(
    ("said", "message"),
    [
        ([], "frame timings are an object"),
        ({"fps": 60}, "frame timings do not take fps"),
        ({"source": ""}, "source is a name"),
        ({"source": 3}, "source is a name"),
        ({"source": "x" * 41}, "source is a name"),
        ({"frame_ms": "16"}, "frame_ms is a list"),
        ({"frame_ms": [0.0] * (ENTRIES_MAX + 1)}, "frame_ms is a list"),
        ({"frame_ms": [-1]}, "frame_ms is a number from 0"),
        ({"frame_ms": [True]}, "frame_ms is a number from 0"),
        ({"frame_ms": [float("nan")]}, "frame_ms is a number from 0"),
        ({"frames": -1}, "frames is a whole number"),
        ({"frames": True}, "frames is a whole number"),
        ({"frames": 1.5}, "frames is a whole number"),
        ({"frames": 2, "janky_frames": 3}, "janky_frames is at most frames"),
        ({"app": 3}, "app and note are text"),
        ({"note": None}, "app and note are text"),
        ({"long_tasks": {}}, "long_tasks is a list"),
        ({"long_tasks": [1]}, "each of long_tasks"),
        ({"long_tasks": [{"at_ms": 1}]}, "long_tasks' ms is a number"),
        ({"layout_shifts": [{"score": 1}]}, "layout_shifts' at_ms is a number"),
    ],
)
def test_a_malformed_account_is_refused_saying_why(said: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        read(said)
