# SPDX-License-Identifier: Apache-2.0
"""Followed elements' bounds read again and again beside a motion capture's pictures -- no faster than pictures are
taken, timed from the first picture, stopped where reading fails or at the most reads one capture keeps -- and the
host's frame timings handed from the runtime to every tool call."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.config.model import SimConfig
from sim_mirror.connectors.base import ConnectorError, Crop
from sim_mirror.core import motion as motion_module
from sim_mirror.core.actions import ActionError
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.motion import MotionCapture
from sim_mirror.core.runtime import Runtime
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FakeConnector, MemoryStateStore, StaticConfig
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.rig import DeviceRig, scope

ROW = Crop(16.0, 293.0, 370.0, 52.0)


class Clocked:
    def __init__(self, rig: DeviceRig, instance: DeviceInstance) -> None:
        self.rig, self.instance = rig, instance

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.now += seconds
        await asyncio.sleep(0)

    def capture(self, bounds: Any) -> MotionCapture:
        return MotionCapture(self.instance, width=160, fps=60, clock=self.rig.clock, sleep=self.sleep, bounds=bounds)


async def rigged(tmp_path: Path) -> Clocked:
    engine = PictureEngine(lambda n: picture(boxes=[(0, 4 * min(n, 10), 60, 30, 0)]))
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=engine))
    return Clocked(rig, await rig.up())


async def test_bounds_are_read_beside_the_pictures_and_timed_from_the_first(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    asked: list[float] = []

    async def bounds() -> dict[str, Crop | None]:
        asked.append(r.rig.clock())
        r.rig.clock.now += 0.004
        return {"e2": ROW if len(asked) < 5 else None}

    captured = await r.capture(bounds).run(None, before_s=0, settle_s=0.2, max_s=2)
    assert captured.reads_trouble == "" and len(captured.reads) >= 5
    assert captured.started == pytest.approx(100.0, abs=0.05)
    first, later = captured.reads[0], captured.reads[5]
    assert first[1] == {"e2": ROW} and later[1] == {"e2": None}
    # Read at most once a picture's interval: never faster than the pictures.
    gaps = [b[0] - a[0] for a, b in zip(captured.reads, captured.reads[1:], strict=False)]
    assert min(gaps) >= 1 / 60 - 1e-6


async def test_bounds_read_slower_than_the_pictures_carry_on_from_now(tmp_path: Path) -> None:
    r = await rigged(tmp_path)

    async def slow() -> dict[str, Crop | None]:
        r.rig.clock.now += 0.05
        return {"e2": ROW}

    captured = await r.capture(slow).run(None, before_s=0, settle_s=0.2, max_s=1)
    gaps = [b[0] - a[0] for a, b in zip(captured.reads, captured.reads[1:], strict=False)]
    assert gaps and min(gaps) >= 0.05 - 1e-6


@pytest.mark.parametrize("error", [ActionError("e2 went"), ConnectorError("the helper went away")])
async def test_reading_bounds_that_fails_stops_reading_and_says_why(tmp_path: Path, error: Exception) -> None:
    r = await rigged(tmp_path)
    calls = 0

    async def failing() -> dict[str, Crop | None]:
        nonlocal calls
        calls += 1
        if calls == 3:
            raise error
        return {"e2": ROW}

    captured = await r.capture(failing).run(None, before_s=0, settle_s=0.2, max_s=1)
    assert len(captured.reads) == 2 and captured.reads_trouble == str(error)
    assert captured.frames, "the pictures go on"


async def test_bounds_stop_at_the_most_reads_one_capture_keeps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(motion_module, "READS_MAX", 3)
    r = await rigged(tmp_path)

    async def bounds() -> dict[str, Crop | None]:
        return {"e2": ROW}

    captured = await r.capture(bounds).run(None, before_s=0, settle_s=0.2, max_s=1)
    assert len(captured.reads) == 3


async def test_a_capture_without_bounds_reads_none(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    captured = await r.capture(None).run(None, before_s=0, settle_s=0.1, max_s=1)
    assert captured.reads == [] and captured.reads_trouble == ""


class HostTimings:
    async def begin(self, device: Any, app: str | None) -> None:
        return None

    async def end(self, device: Any, app: str | None) -> None:
        return None


def test_a_hosts_frame_timings_reach_every_tool_call(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    host = HostTimings()
    caller = Caller(scope("tp-1"), key="agent-1", title="Claude")
    config = StaticConfig(SimConfig.defaults())
    runtime = Runtime.build(
        config=config, state=MemoryStateStore(tmp_path), memory=rig.memory, policy=rig.policy, frame_timings=host
    )
    assert runtime.frame_timings is host and runtime.tool_context(caller).frame_timings is host
    plain = Runtime.build(config=config, state=MemoryStateStore(tmp_path), memory=rig.memory, policy=rig.policy)
    assert plain.tool_context(caller).frame_timings is None
