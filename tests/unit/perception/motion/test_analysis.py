# SPDX-License-Identifier: Apache-2.0
"""A run of made-up pictures read as motion: runs, holds and hitches, jumps, settling, and each region's path."""

from __future__ import annotations

from collections.abc import Sequence
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from sim_mirror.perception.motion.analysis import (
    Frame,
    Gesture,
    Motion,
    Region,
    analyse,
    first_change,
    monotonic_break,
    overshoot,
    peak_speed,
    region_jumps,
    report,
)
from sim_mirror.perception.motion.frames import PictureUnreadable, Rect

STEP = 1 / 60
BLOCK = Rect(16, 36, 48, 28)


def screen(x: float = 0, y: float = 0, *, flash: bool = False, size: tuple[int, int] = (100, 200)) -> bytes:
    """A white screen with a textured block at (20 + x, 40 + y), and a dark band across it when `flash`."""
    image = Image.new("L", size, 255)
    draw = ImageDraw.Draw(image)
    for n in range(5):
        left = 20 + round(x) + 8 * n
        draw.rectangle((left, 40 + round(y), left + 4, 48 + round(y) + 2 * n), fill=20 + 40 * n)
    if flash:
        draw.rectangle((0, 120, 99, 160), fill=0)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def motion(
    ys: Sequence[float],
    *,
    xs: Sequence[float] | None = None,
    flash: Sequence[int] = (),
    step: float = STEP,
    track: bool = True,
    gestures: Sequence[Gesture] = (),
    settled: bool = True,
) -> Motion:
    frames = [Frame(n * step, screen(xs[n] if xs else 0, y, flash=n in flash)) for n, y in enumerate(ys)]
    return analyse(frames, track={"block": BLOCK} if track else None, gestures=gestures, settled=settled)


def test_a_still_screen_has_no_motion_and_nothing_to_settle() -> None:
    still = motion([0] * 10)
    said = report(still)
    assert still.runs == [] and still.holds == [] and still.jumps == [] and still.last_change is None
    assert said["settle"] == {"settled": True, "last_change_ms": None, "after_gestures_ms": None}
    assert said["motion"]["fps"] == 0 and said["motion"]["longest_hold_ms"] == 0
    assert said["frames"] == 10 and said["sampled_fps"] == 60.0 and said["longest_gap_ms"] == 17


def test_a_smooth_move_is_one_run_with_no_holds_and_a_path_in_one_direction() -> None:
    moved = motion([0] * 5 + [3 * n for n in range(1, 11)] + [30] * 10)
    assert len(moved.runs) == 1 and moved.holds == []
    run = moved.runs[0]
    assert (run.first, run.last, run.changed, run.held) == (5, 14, 10, 0)
    assert run.fps == pytest.approx(10 / (10 * STEP))
    region = moved.regions["block"]
    assert region.extent() == (0.0, pytest.approx(30, abs=0.5)) and region.axis() == 1
    said = report(moved)["regions"]["block"]
    assert said["monotonic"] is True and said["overshoot_pt"] == 0.0 and said["lost_at_ms"] is None
    assert said["peak_speed_pt_s"] == pytest.approx(180, abs=10) and said["first_change_ms"] == 83
    assert said["path"][0] == [0, 0.0, 0.0] and said["final"] == [0.0, pytest.approx(30, abs=0.5)]


def test_holding_still_mid_motion_is_a_hold_and_past_the_threshold_a_hitch() -> None:
    held = motion([0] * 3 + [4, 8, 8, 8, 8, 12, 16] + [16] * 10)
    assert len(held.runs) == 1 and held.runs[0].held == 3
    assert [round(hold.seconds * 1000) for hold in held.holds] == [67]
    assert held.hitch_s == 0.05 and len(held.hitches) == 1
    said = report(held)["motion"]
    assert said["hitches"] == [{"frame": 4, "at_ms": 67, "ms": 67}] and said["longest_hold_ms"] == 67


def test_changes_far_apart_are_separate_runs() -> None:
    apart = motion([0, 4, 8] + [8] * 20 + [12, 16] + [16] * 5)
    assert len(apart.runs) == 2 and apart.holds == []


def test_a_change_in_one_picture_with_stillness_either_side_is_a_jump() -> None:
    jumped = motion([0] * 5, flash=(2, 3, 4))
    assert [jump.frame for jump in jumped.jumps] == [2]
    said = report(jumped)["motion"]["jumps"][0]
    assert said["box"] == [0.0, 120.0, 100.0, 41.0] and said["changed_pct"] == pytest.approx(20.5, abs=0.1)
    assert motion([0] * 4 + [1] + [1] * 3).jumps == [], "a small change is no jump"
    assert motion([0] * 4, flash=(3,)).jumps == [], "a change in the last picture has no stillness after it"


def test_settling_is_the_last_change_and_how_long_after_the_last_gesture() -> None:
    settled = motion([0] * 3 + [5, 10] + [10] * 5, gestures=[Gesture("swipe", 0.01, 0.04)])
    said = report(settled)
    assert said["settle"] == {"settled": True, "last_change_ms": 67, "after_gestures_ms": 27}
    assert said["gestures"] == [{"kind": "swipe", "start_ms": 10, "end_ms": 40}]
    early = motion([0, 5, 5], gestures=[Gesture("tap", 0.5, 0.6)])
    assert report(early)["settle"]["after_gestures_ms"] == 0


def test_a_region_outside_the_screen_is_not_followed() -> None:
    frames = [Frame(0, screen()), Frame(STEP, screen())]
    read = analyse(frames, track={"gone": Rect(500, 500, 10, 10)})
    assert report(read)["regions"]["gone"] == {
        "rect": [500.0, 500.0, 10.0, 10.0],
        "unfollowed": "it is outside the screen",
    }


def test_parts_left_out_never_count_and_a_picture_of_another_size_is_made_the_first_s() -> None:
    frames = [Frame(0, screen()), Frame(STEP, screen(flash=True)), Frame(2 * STEP, screen())]
    assert analyse(frames, ignore=[Rect(0, 100, 100, 100)], scale=1.0).runs == []
    assert analyse(frames).runs, "the same band counts when nothing is left out"
    resized = analyse([Frame(0, screen()), Frame(STEP, screen(size=(200, 400)))])
    assert resized.size == (100, 200)


def test_no_pictures_a_scale_of_nothing_and_an_unreadable_picture_are_refused() -> None:
    with pytest.raises(ValueError, match="no pictures"):
        analyse([])
    with pytest.raises(ValueError, match="pixels per point"):
        analyse([Frame(0, screen())], scale=0)
    with pytest.raises(PictureUnreadable):
        analyse([Frame(0, b"nothing")])


def test_one_picture_has_no_pace() -> None:
    one = motion([0], track=False)
    assert (one.duration, one.interval, one.sampled_fps, one.longest_gap) == (0.0, 0.0, 0.0, 0.0)
    assert one.gestures_end == 0.0 and one.motion_fps == 0.0


def test_going_back_breaks_one_direction_and_an_overshoot_is_measured() -> None:
    region = Region("r", Rect(0, 0, 1, 1), path=[(0, 0), (0, 10), (0, 34), (0, 30), (0, 30)])
    assert monotonic_break(region, 1, 1.0) == 3 and overshoot(region, 1, 1.0) == 4
    back = Region("r", Rect(0, 0, 1, 1), path=[(0, 0), (0, -20), (0, 3), (0, 0)])
    assert overshoot(back, 1, 1.0) == 3 and monotonic_break(back, 1, 1.0) == 2
    assert monotonic_break(Region("r", Rect(0, 0, 1, 1), path=[(0, 0), (0, 0.5)]), 1, 1.0) is None
    assert overshoot(Region("r", Rect(0, 0, 1, 1)), 1, 1.0) == 0.0


def test_a_snap_is_a_region_jump_and_speed_skips_pictures_taken_at_once() -> None:
    region = Region("r", Rect(0, 0, 1, 1), path=[(0, 0), (0, 0), (0, 20), (0, 20), (0, 20)])
    assert region_jumps(region) == [2]
    assert peak_speed(region, [0.0, 0.0, 0.1, 0.2, 0.3]) == pytest.approx(200)
    assert region.axis() == 1 and Region("r", Rect(0, 0, 1, 1), path=[(5, 0)]).axis() == 0


def test_the_first_change_after_a_time_of_the_screen_or_a_region() -> None:
    moved = motion([0, 0, 0, 6, 6])
    assert first_change(moved, 0.0) == 3 and first_change(moved, 0.06) is None
    assert first_change(moved, 0.0, moved.regions["block"]) == 3
    assert first_change(motion([0] * 3), 0.0) is None


# -- elements followed by their bounds -----------------------------------------------------------------------------


def viewed(reads: list[tuple[float, Rect | None]], count: int = 6) -> Motion:
    frames = [Frame(n * 0.1, screen(0, n * 2)) for n in range(count)]
    return analyse(frames, track={"button": Rect(0, 0, 10, 10)}, views={"button": reads})


def test_an_element_is_placed_between_its_reads_and_says_how_it_was_read() -> None:
    found = viewed([(0.0, Rect(10, 20, 40, 10)), (0.2, Rect(30, 20, 40, 14)), (0.4, Rect(30, 60, 40, 14))])
    button = found.regions["button"]
    assert button.rect == Rect(10, 20, 40, 10)
    assert button.path == [(0.0, 0.0), (10.0, 0.0), (20.0, 0.0), (20.0, 20.0), (20.0, 40.0), (20.0, 40.0)]
    assert button.fits == [0.0] * 6
    assert button.sizes[1] == (40.0, 12.0)
    said = report(found)["regions"]["button"]
    assert said["followed"] == "bounds" and said["reads"] == 3
    assert said["read_every_ms"] == 200 and said["interpolated"] is True and said["resized_pt"] == 4.0


def test_an_element_before_its_first_read_is_where_that_read_found_it() -> None:
    found = viewed([(0.15, Rect(10, 20, 40, 10)), (0.15, Rect(50, 20, 40, 10))], count=3)
    # Two reads at one time: the later is taken from there on, with nothing to draw a line between.
    assert found.regions["button"].path == [(0.0, 0.0), (0.0, 0.0), (40.0, 0.0)]


def test_an_element_gone_is_lost_from_the_read_that_found_it_gone() -> None:
    found = viewed([(0.0, Rect(10, 20, 40, 10)), (0.15, Rect(20, 20, 40, 10)), (0.25, None)], count=5)
    button = found.regions["button"]
    assert button.lost_at == 3
    assert button.path[3] == button.path[2] and button.sizes[4] == (40.0, 10.0)
    # Between a read that found it and one that found it gone, it stays where it was last seen.
    assert button.path[2] == (10.0, 0.0)


def test_an_element_never_read_or_gone_as_the_capture_began_is_not_followed() -> None:
    gone = viewed([(0.0, None), (0.1, Rect(0, 0, 4, 4))])
    assert gone.regions["button"].unfollowed == "it was not read on screen as the capture began"
    never = viewed([])
    said = report(never)["regions"]["button"]
    assert said == {"rect": [0.0, 0.0, 10.0, 10.0], "followed": "bounds", "unfollowed": "its bounds were never read"}


def test_one_read_has_no_pace_and_an_element_read_each_picture_is_not_placed_between() -> None:
    one = report(viewed([(0.0, Rect(10, 20, 40, 10))], count=1))["regions"]["button"]
    assert one["read_every_ms"] is None and one["interpolated"] is False and one["resized_pt"] == 0.0


def test_a_view_report_with_no_sizes_measures_from_the_rect() -> None:
    from sim_mirror.perception.motion.analysis import _view_report

    found = viewed([(0.0, Rect(10, 20, 40, 10))], count=2)
    button = found.regions["button"]
    button.sizes = []
    assert _view_report(found, button)["resized_pt"] == 0.0


def test_timings_are_carried_into_the_report() -> None:
    from sim_mirror.perception.motion.timings import FrameTimings

    frames = [Frame(0.0, screen()), Frame(STEP, screen())]
    found = analyse(frames, timings=[FrameTimings("host", frames=10, janky=1)])
    assert report(found)["timings"][0]["jank_pct"] == 10.0
