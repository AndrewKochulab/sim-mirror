# SPDX-License-Identifier: Apache-2.0
"""Capturing motion: pictures on a schedule before, while and after steps play, until the screen holds still -- and
what happens when the screen cannot be read, or the capture runs long."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.connectors.base import ConnectorError, Crop, Shot
from sim_mirror.core import motion as motion_module
from sim_mirror.core.actions import Acted, ActionError
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.motion import MotionCapture, _timed
from sim_mirror.perception.motion.analysis import Gesture
from sim_mirror.perception.motion.frames import Rect
from sim_mirror.testing.fakes import FakeConnector
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.rig import DeviceRig


class Clocked:
    def __init__(self, rig: DeviceRig, instance: DeviceInstance) -> None:
        self.rig, self.instance = rig, instance

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.now += seconds
        await asyncio.sleep(0)

    def capture(self, **options: Any) -> MotionCapture:
        values = {"width": 160, "fps": 60, **options}
        return MotionCapture(self.instance, clock=self.rig.clock, sleep=self.sleep, **values)


async def rigged(tmp_path: Path, engine: PictureEngine) -> Clocked:
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=engine))
    return Clocked(rig, await rig.up())


def moving_until(look: int) -> PictureEngine:
    return PictureEngine(lambda n: picture(boxes=[(0, 4 * min(n, look), 60, 30, 0)]))


async def test_pictures_are_taken_before_while_and_after_the_steps_until_the_screen_holds_still(
    tmp_path: Path,
) -> None:
    r = await rigged(tmp_path, moving_until(30))
    played: list[float] = []

    async def play() -> Acted:
        played.append(r.rig.clock())
        return Acted("ok tap (5,5)", completed_steps=1)

    captured = await r.capture().run(play, before_s=0.1, settle_s=0.2, max_s=5)
    assert captured.settled is True and captured.acted is not None and captured.acted.completed_steps == 1
    assert captured.frames[0].t == 0.0 and played[0] - 100.0 == pytest.approx(0.1, abs=0.05)
    last_change = 30 / 60
    assert captured.frames[-1].t == pytest.approx(last_change + 0.2, abs=0.05)
    assert captured.scale == pytest.approx(160 / 402) and captured.trouble == ""


async def test_a_screen_that_keeps_moving_ends_at_the_limit_unsettled(tmp_path: Path) -> None:
    r = await rigged(tmp_path, moving_until(10_000))
    captured = await r.capture().run(None, before_s=0, settle_s=0.2, max_s=0.5)
    assert captured.settled is False and captured.frames[-1].t == pytest.approx(0.5, abs=0.04)


async def test_a_part_left_out_does_not_keep_the_capture_going(tmp_path: Path) -> None:
    caret = PictureEngine(lambda n: picture(boxes=[(10, 10, 4, 20, 0 if n % 2 else 255)]))
    r = await rigged(tmp_path, caret)
    captured = await r.capture(ignore=[Rect(0, 0, 100, 100)]).run(None, before_s=0, settle_s=0.2, max_s=3)
    assert captured.settled is True and captured.frames[-1].t == pytest.approx(0.2, abs=0.04)


async def test_a_screen_that_cannot_be_read_at_all_is_refused_saying_why(tmp_path: Path) -> None:
    engine = moving_until(0)
    engine.screenshot_errors = [ConnectorError("the screen went dark")]
    r = await rigged(tmp_path, engine)
    with pytest.raises(ActionError, match="no picture of the screen was taken: the screen went dark"):
        await r.capture().run(None, before_s=0.1, settle_s=0.2, max_s=1)


class FailsAfter(PictureEngine):
    def __init__(self, good: int) -> None:
        super().__init__(lambda n: picture(boxes=[(0, 4 * n, 60, 30, 0)]))
        self.good = good

    async def screenshot(self, *, max_width: int, quality: int, crop: Crop | None = None) -> Shot:
        if self.looks >= self.good:
            raise ConnectorError("the cable came out")
        return await super().screenshot(max_width=max_width, quality=quality, crop=crop)


async def test_a_screen_lost_mid_capture_keeps_what_was_taken_and_says_why(tmp_path: Path) -> None:
    r = await rigged(tmp_path, FailsAfter(5))

    async def play() -> Acted:
        return Acted("ok")

    captured = await r.capture().run(play, before_s=0.5, settle_s=0.2, max_s=2)
    assert len(captured.frames) == 5 and captured.trouble == "the cable came out" and captured.settled is False


async def test_the_capture_stops_at_its_most_pictures(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(motion_module, "FRAMES_MAX", 6)
    r = await rigged(tmp_path, moving_until(10_000))
    captured = await r.capture().run(None, before_s=0, settle_s=0.2, max_s=5)
    assert len(captured.frames) == 6 and captured.settled is False


class Slow(PictureEngine):
    """Screenshots that each take 50 ms: slower than the schedule."""

    def __init__(self, clock: Any) -> None:
        super().__init__(lambda n: picture())
        self.clock = clock

    async def screenshot(self, *, max_width: int, quality: int, crop: Crop | None = None) -> Shot:
        self.clock.now += 0.05
        return await super().screenshot(max_width=max_width, quality=quality, crop=crop)


async def test_screenshots_slower_than_the_schedule_carry_on_from_now(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=Slow(None)))
    instance = await rig.up()
    engine = rig.idb.engine if rig.idb is not None else None
    assert isinstance(engine, Slow)
    engine.clock = rig.clock
    r = Clocked(rig, instance)
    captured = await r.capture(fps=60).run(None, before_s=0, settle_s=0.2, max_s=2)
    gaps = [b.t - a.t for a, b in zip(captured.frames, captured.frames[1:], strict=False)]
    assert gaps and all(gap == pytest.approx(0.05) for gap in gaps)


async def test_a_device_not_ready_is_refused(tmp_path: Path) -> None:
    r = await rigged(tmp_path, moving_until(0))
    r.instance.session = None
    with pytest.raises(ActionError, match="not ready yet"):
        r.capture()


def test_gestures_are_timed_from_their_intent_and_their_end() -> None:
    stamped: list[tuple[float, Any]] = [
        (1.0, "not an event"),
        (1.0, {"type": "state"}),
        (1.0, {"type": "agent", "id": "a1", "phase": "intent", "gesture": {"kind": "look", "duration_ms": 0}}),
        (1.1, {"type": "agent", "id": "a2", "phase": "intent", "gesture": {"kind": "swipe", "duration_ms": 300}}),
        (1.2, {"type": "agent", "id": "a3", "phase": "intent", "gesture": {}}),
        (1.3, {"type": "agent", "id": "a9", "phase": "done", "ok": True}),
        (1.5, {"type": "agent", "id": "a2", "phase": "done", "ok": True}),
        (1.6, {"type": "agent", "id": "a4", "phase": "intent", "gesture": {"kind": "tap", "duration_ms": 900}}),
        (1.7, {"type": "agent", "id": "a4", "phase": "done", "ok": True}),
        (1.8, {"type": "agent", "id": "a1", "phase": "done", "ok": True}),
    ]
    timed = _timed(stamped, 1.0)
    assert [(g.kind, round(g.start, 3), round(g.end, 3)) for g in timed] == [("swipe", 0.2, 0.5), ("tap", 0.6, 0.7)]
    assert all(isinstance(g, Gesture) for g in timed)
