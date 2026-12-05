# SPDX-License-Identifier: Apache-2.0
"""`sim_motion` following an element by its bounds, reporting the app's own frame timings beside its pictures, and
showing a held press's pictures."""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.connectors.base import Capability, ConnectorError, Crop
from sim_mirror.core.actions import AgentActions
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FakeConnector, FakeEngine
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.tools.context import ToolContext
from sim_mirror.tools.motion import _timings_line, summary
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result

REGISTRY = ToolRegistry()
CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude · notes")


def still(n: int) -> bytes:
    return picture(boxes=[(10, 60, 120, 12, 40)])


class Rigged:
    def __init__(self, rig: DeviceRig, instance: DeviceInstance, engine: FakeEngine) -> None:
        self.rig, self.instance, self.engine = rig, instance, engine
        self.actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=self.sleep)

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.now += seconds
        await asyncio.sleep(0)


async def rigged(tmp_path: Path) -> Rigged:
    engine = PictureEngine(still)
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=engine))
    rig.config.set(recording_folder=str(tmp_path / "Movies"))
    return Rigged(rig, await rig.up(), engine)


async def use(r: Rigged, arguments: dict[str, Any], **changes: Any) -> Result:
    ctx = ToolContext(
        manager=r.rig.manager,
        actions=r.actions,
        caller=CALLER,
        config=r.rig.config.get(CALLER.scope),
        copy=r.rig.copy,
        sleep=r.sleep,
        clock=r.rig.clock,
    )
    return await REGISTRY.call("sim_motion", arguments, dataclasses.replace(ctx, **changes))


def said(result: Result) -> str:
    return str(result["content"][0]["text"])


class HostTimings:
    def __init__(self, answer: Mapping[str, Any] | None) -> None:
        self.answer = answer
        self.calls: list[tuple[str, str | None]] = []

    async def begin(self, device: Any, app: str | None) -> None:
        self.calls.append(("begin", app))

    async def end(self, device: Any, app: str | None) -> Mapping[str, Any] | None:
        self.calls.append(("end", app))
        return self.answer


async def test_an_element_tracked_by_its_ref_is_followed_by_its_bounds(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    await r.actions.snapshot(r.instance, CALLER, mode="full", max_elements=120)
    result = await use(
        r,
        {"track": {"row": {"ref": "e2"}}, "expect": [{"no_layout_shift": "row"}], "settle_ms": 100, "evidence": False},
    )
    report = result["structuredContent"]
    region = report["regions"]["row"]
    assert region["followed"] == "bounds" and region["reads"] >= 2
    assert result["isError"] is False, said(result)
    assert "row (by its bounds: " in said(result) and " reads every " in said(result)
    assert "bounds_error" not in report


async def test_a_ref_not_on_screen_is_refused_before_anything_is_played(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    result = await use(r, {"track": {"row": {"ref": "e999"}}})
    assert result["isError"] is True and "nothing was played: e999 not on screen now" in said(result)
    assert r.engine.looks == 0  # type: ignore[attr-defined]


async def test_a_ref_on_a_device_whose_elements_cannot_be_read_is_refused(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    r.instance.capabilities = frozenset({Capability.SCREENSHOT, Capability.INPUT_TOUCH})
    result = await use(r, {"track": {"row": {"ref": "e2"}}})
    assert result["isError"] is True and "a region tracked by its ref needs" in said(result)


async def test_reading_bounds_that_stops_early_is_said(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    real = r.actions.bounds

    async def failing(*args: Any) -> Any:
        read = await real(*args)
        calls = 0

        async def once() -> dict[str, Crop | None]:
            nonlocal calls
            calls += 1
            if calls > 1:
                raise ConnectorError("the helper went away")
            return await read()

        return once

    r.actions.bounds = failing  # type: ignore[method-assign]
    result = await use(r, {"track": {"row": {"ref": "e2"}}, "settle_ms": 100, "evidence": False})
    assert result["structuredContent"]["bounds_error"] == "the helper went away"
    assert "note: reading the elements' bounds stopped early: the helper went away" in said(result)


@pytest.mark.parametrize("app", [5, "", "has space", "x" * 300])
async def test_an_app_that_is_not_an_identifier_is_refused(tmp_path: Path, app: Any) -> None:
    r = await rigged(tmp_path)
    result = await use(r, {"app": app})
    assert result["isError"] is True and "app is a bundle id or an Android package" in said(result)


async def test_a_hosts_frame_timings_are_reported_and_judged(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    host = HostTimings(
        {"source": "page", "frames": 4, "janky_frames": 1, "frame_ms": [16, 17, 16, 80],
         "long_tasks": [{"at_ms": 10, "ms": 120}]}
    )  # fmt: skip
    result = await use(
        r,
        {"app": "com.example.app", "expect": [{"max_frame_ms": 50}], "settle_ms": 100, "evidence": False},
        frame_timings=host,
    )
    assert host.calls == [("begin", "com.example.app"), ("end", "com.example.app")]
    report = result["structuredContent"]
    assert report["timings"][0]["source"] == "page"
    assert report["checks"][0]["passed"] is False and result["isError"] is True
    assert any(line.startswith("frames: page: 4 frames, 25% janky") for line in said(result).splitlines())


async def test_a_held_press_in_the_steps_shows_its_pictures(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    result = await use(r, {"steps": [{"press": [100, 200], "capture": True}], "settle_ms": 100, "evidence": False})
    report = result["structuredContent"]
    assert report["pressed"][0]["step"] == 1 and report["pressed"][0]["pictures"] == 1
    assert [block["mimeType"] for block in result["content"][1:]] == ["image/jpeg", "image/png"]


def test_a_sources_timings_are_said_in_a_line() -> None:
    assert _timings_line({"source": "page"}) == "page: nothing measured"
    full = _timings_line(
        {
            "source": "android-gfxinfo",
            "app": "com.example",
            "frames": 90,
            "jank_pct": 3.3,
            "frame_ms": {"p50": 8, "p90": 12, "p95": 14, "p99": 30, "max": None},
            "missed_vsync": 2,
            "long_tasks": [{"at_ms": 1, "ms": 60}, {"at_ms": 2, "ms": 90}],
            "layout_shifts": [{"at_ms": 5, "score": 0.1}],
            "note": "partial",
        }
    )
    assert full == (
        "android-gfxinfo (com.example): 90 frames, 3.3% janky, frame time p50 8ms, p90 12ms, p99 30ms, "
        "2 missed vsync, 2 long tasks, longest 90ms, 1 layout shifts, note: partial"
    )
    assert _timings_line({"source": "page", "frames": 3, "jank_pct": None}) == "page: 3 frames"


def test_the_summary_says_a_region_read_once_by_its_bounds() -> None:
    report: dict[str, Any] = {
        "frames": 2,
        "duration_ms": 16,
        "sampled_fps": 60.0,
        "longest_gap_ms": 16,
        "size": [160, 348],
        "gestures": [],
        "motion": {"runs": [], "fps": 0, "longest_hold_ms": 0, "hitch_ms": 50, "hitches": [], "jumps": []},
        "settle": {"settled": True, "last_change_ms": None, "after_gestures_ms": None},
        "regions": {
            "row": {
                "followed": "bounds",
                "reads": 1,
                "read_every_ms": None,
                "interpolated": False,
                "resized_pt": 0.0,
                "final": [0.0, 0.0],
                "extent": [0.0, 0.0],
                "lost_at_ms": None,
                "peak_speed_pt_s": 0,
                "overshoot_pt": 0.0,
                "monotonic": True,
                "changed_pct_max": 0.0,
            },
        },
        "timings": [{"source": "page", "frames": 1}],
    }
    lines = summary(report)
    assert any(line.startswith("row (by its bounds: 1 reads; resized 0pt): ") for line in lines)
    assert "frames: page: 1 frames" in lines
