# SPDX-License-Identifier: Apache-2.0
"""`sim_motion` end to end on a rigged device whose screenshots are a script of made-up pictures: steps played while
pictures are taken, the motion read and checked, and the evidence kept."""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import json
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.connectors.base import Capability
from sim_mirror.core.actions import AgentActions
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FakeConnector, FakeEngine
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.testing.web import CannedWeb
from sim_mirror.tools.context import ToolContext
from sim_mirror.tools.motion import summary
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result
from sim_mirror.web.console import WatchedConsole
from sim_mirror.web.page import PageInfo

REGISTRY = ToolRegistry()
CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude · notes")
#: A pull: still for 15 pictures, down 30 pixels over 15, back over 15, then still.
PULL = [0] * 15 + [2 * n for n in range(1, 16)] + [30 - 2 * n for n in range(1, 16)] + [0] * 60


def scene(header: int, content: int, *, bar: int = 0) -> bytes:
    """A 160x348 screen: a textured header at 20 pixels down, rows of content from 60, and a bar at the bottom that
    grows `bar` pixels taller."""
    boxes = [(8 + 16 * n, 20 + header, 8, 10, 30 + 20 * (n % 4)) for n in range(9)]
    boxes += [(10, 60 + content + 30 * row, 120, 12, 40 + 15 * (row % 5)) for row in range(8)]
    boxes += [(140, 64 + content + 30 * row, 10, 4, 0) for row in range(8)]
    boxes += [(0, 320 - bar, 160, 28 + bar, 90)] + [(20 + 30 * n, 326 - bar, 10, 10, 200) for n in range(4)]
    return picture(boxes=boxes)


def scripted(script: Callable[[int], bytes]) -> PictureEngine:
    cache: dict[int, bytes] = {}

    def look(n: int) -> bytes:
        if n not in cache:
            cache[n] = script(n)
        return cache[n]

    return PictureEngine(look)


class Rigged:
    def __init__(self, rig: DeviceRig, instance: DeviceInstance) -> None:
        self.rig, self.instance = rig, instance

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.now += seconds
        await asyncio.sleep(0)


async def rigged(tmp_path: Path, engine: FakeEngine) -> Rigged:
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=engine))
    rig.config.set(recording_folder=str(tmp_path / "Movies"))
    return Rigged(rig, await rig.up())


async def use(r: Rigged, arguments: dict[str, Any], **changes: Any) -> Result:
    ctx = ToolContext(
        manager=r.rig.manager,
        actions=AgentActions(r.rig.manager, r.rig.config, clock=r.rig.clock, sleep=r.sleep),
        caller=CALLER,
        config=r.rig.config.get(CALLER.scope),
        copy=r.rig.copy,
        sleep=r.sleep,
        clock=r.rig.clock,
    )
    return await REGISTRY.call("sim_motion", arguments, dataclasses.replace(ctx, **changes))


def said(result: Result) -> str:
    return str(result["content"][0]["text"])


HEADER = {"x": 0, "y": 40, "w": 402, "h": 50}
CONTENT = {"x": 0, "y": 140, "w": 402, "h": 300}
DRAG = {"drag": {"path": [[200, 300], [200, 500]], "ms": 300}}


async def test_a_header_that_moves_as_one_with_the_content_during_a_pull_passes(tmp_path: Path) -> None:
    r = await rigged(tmp_path, scripted(lambda n: scene(PULL[min(n, len(PULL) - 1)], PULL[min(n, len(PULL) - 1)])))
    result = await use(
        r,
        {
            "steps": [DRAG],
            "track": {"header": HEADER, "content": CONTENT},
            "expect": [
                {"moves_with": ["header", "content"], "tolerance_pt": 3},
                {"returns": "header"},
                {"no_jump": "header"},
                {"settles_within_ms": 2000},
            ],
            "label": "Pull to refresh",
        },
    )
    report = result["structuredContent"]
    assert result["isError"] is False, said(result)
    assert report["passed"] is True and [check["passed"] for check in report["checks"]] == [True] * 4
    assert report["regions"]["header"]["extent"][1] == pytest.approx(30 / (160 / 402), abs=3)
    assert report["gestures"] and report["gestures"][0]["kind"] == "drag"
    assert report["settle"]["settled"] is True and len(report["motion"]["runs"]) == 1
    text = said(result)
    assert text.splitlines()[0].startswith("ok drag")
    assert "checks: 4 of 4 passed" in text and "header: out to 0,75" in text
    sheet, kept = Path(report["evidence"]["sheet"]), Path(report["evidence"]["report"])
    assert sheet.parent == tmp_path / "Movies" / "motion" and "pull-to-refresh.motion" in sheet.name
    assert stat.S_IMODE(sheet.stat().st_mode) == 0o600 and sheet.read_bytes().startswith(b"\x89PNG")
    assert json.loads(kept.read_text())["evidence"] == report["evidence"]


async def test_a_header_left_behind_by_the_content_fails_with_where(tmp_path: Path) -> None:
    def apart(n: int) -> bytes:
        pull = PULL[min(n, len(PULL) - 1)]
        return scene(pull // 2, pull)

    r = await rigged(tmp_path, scripted(apart))
    result = await use(
        r,
        {
            "steps": [DRAG],
            "track": {"header": HEADER, "content": CONTENT},
            "expect": [{"moves_with": ["header", "content"]}],
            "evidence": False,
        },
    )
    check = result["structuredContent"]["checks"][0]
    assert result["isError"] is True and check["passed"] is False and check["frame"] is not None
    assert "FAIL" in said(result) and "evidence" not in result["structuredContent"]


async def test_a_bar_that_reopens_in_the_bounce_is_not_still_and_the_sheet_is_shown(tmp_path: Path) -> None:
    def bounce(n: int) -> bytes:
        bounced = 25 <= n < 35
        return scene(0, -(PULL[min(n, len(PULL) - 1)]), bar=20 if bounced else 0)

    r = await rigged(tmp_path, scripted(bounce))
    result = await use(
        r,
        {
            "steps": [{"swipe": {"from": [200, 600], "direction": "up"}}],
            "track": {"bar": {"x": 0, "y": 780, "w": 402, "h": 94}},
            "expect": [{"still": "bar", "max_changed_pct": 1}],
            "return_image": True,
        },
    )
    check = result["structuredContent"]["checks"][0]
    assert check["passed"] is False and "of bar changed in one picture" in check["detail"]
    image = result["content"][1]
    assert image["mimeType"] == "image/png" and base64.b64decode(image["data"]).startswith(b"\x89PNG")


async def test_a_bar_that_stays_minimised_passes_while_the_content_scrolls(tmp_path: Path) -> None:
    r = await rigged(tmp_path, scripted(lambda n: scene(0, -(PULL[min(n, len(PULL) - 1)]))))
    result = await use(
        r,
        {
            "steps": [{"swipe": {"from": [200, 600], "direction": "up"}}],
            "track": {"bar": {"x": 0, "y": 790, "w": 402, "h": 84}},
            "ignore": [{"x": 0, "y": 0, "w": 402, "h": 20}],
            "expect": [{"still": "bar"}, {"stays": "bar"}],
            "evidence": False,
        },
    )
    assert result["isError"] is False, said(result)


async def test_measuring_without_steps_reads_the_screen_as_it_is(tmp_path: Path) -> None:
    r = await rigged(tmp_path, scripted(lambda n: scene(0, 0)))
    result = await use(r, {"expect": [{"max_hitch_ms": 50}], "settle_ms": 100, "evidence": False})
    report = result["structuredContent"]
    assert report["gestures"] == [] and report["motion"]["runs"] == []
    assert report["checks"][0]["passed"] is None and result["isError"] is True
    assert "motion: nothing moved" in said(result) and "NOT JUDGED" in said(result)


async def test_a_screen_that_never_settles_is_said_to_be_still_moving(tmp_path: Path) -> None:
    r = await rigged(tmp_path, scripted(lambda n: scene(n % 7, n % 7)))
    result = await use(r, {"max_ms": 500, "expect": [{"settles_within_ms": 100}], "evidence": False})
    report = result["structuredContent"]
    assert report["settle"]["settled"] is False and report["checks"][0]["passed"] is False
    assert "still moving when the capture ended" in said(result)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"expect": [{"wobble": 1}]}, "nothing was played: check 1 names one of"),
        ({"track": {"Header": HEADER}}, "a tracked region's name is lower-case"),
        ({"track": [HEADER]}, "track names at most 4 regions"),
        ({"ignore": {"x": 1}}, "ignore lists at most 8 regions"),
        ({"evidence": "yes"}, "evidence is true or false"),
        ({"evidence": False, "return_image": True}, "return_image shows the evidence's contact sheet"),
        ({"label": "!!"}, "label needs a letter or a digit"),
        ({"fps": 500}, "fps"),
        ({"track": {"header": None}}, 'a region is a ref like "e4"'),
    ],
)
async def test_a_malformed_call_is_refused_before_anything_is_taken(
    tmp_path: Path, arguments: dict[str, Any], message: str
) -> None:
    engine = scripted(lambda n: scene(0, 0))
    r = await rigged(tmp_path, engine)
    result = await use(r, arguments)
    assert result["isError"] is True and message in said(result)
    assert engine.looks == 0


async def test_steps_on_a_device_that_cannot_be_touched_are_refused(tmp_path: Path) -> None:
    engine = scripted(lambda n: scene(0, 0))
    r = await rigged(tmp_path, engine)
    r.instance.capabilities = frozenset({Capability.SCREENSHOT})
    result = await use(r, {"steps": [DRAG]})
    assert result["isError"] is True and "sim_motion's steps needs" in said(result)


async def test_a_failed_step_on_a_device_that_went_away_says_so(tmp_path: Path) -> None:
    r = await rigged(tmp_path, scripted(lambda n: scene(0, 0)))

    async def gone(*args: Any) -> bool:
        return True

    r.rig.manager.gone = gone  # type: ignore[method-assign]
    result = await use(r, {"steps": [{"tap": "e99"}], "evidence": False})
    assert result["isError"] is True and "error step 1" in said(result) and "shut down" in said(result)


async def test_evidence_that_cannot_be_written_is_said_and_the_report_still_comes(tmp_path: Path) -> None:
    r = await rigged(tmp_path, scripted(lambda n: scene(0, 0)))
    (tmp_path / "Movies").write_text("a file, not a folder")
    result = await use(r, {"settle_ms": 100})
    assert result["structuredContent"]["evidence"] is None
    assert "the evidence could not be kept" in said(result)


async def test_only_the_newest_captures_are_kept(tmp_path: Path) -> None:
    r = await rigged(tmp_path, scripted(lambda n: scene(0, 0)))
    r.rig.config.set(recording_keep=1)
    first = (await use(r, {"settle_ms": 100}))["structuredContent"]["evidence"]
    second = (await use(r, {"settle_ms": 100}))["structuredContent"]["evidence"]
    assert first["sheet"] != second["sheet"] and Path(second["sheet"]).is_file()
    assert not Path(first["sheet"]).exists() and not Path(first["report"]).exists()


def test_the_summary_says_a_region_not_followed_and_a_lost_one() -> None:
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
            "gone": {"rect": [0, 900, 10, 10], "unfollowed": "it is outside the screen"},
            "spinner": {
                "final": [0.0, 2.0],
                "extent": [0.0, 2.0],
                "lost_at_ms": 16,
                "peak_speed_pt_s": 120,
                "overshoot_pt": 0.0,
                "monotonic": True,
                "changed_pct_max": 40.0,
            },
        },
    }
    lines = summary(report, "the screen could not be read")
    assert "note: taking pictures stopped early: the screen could not be read" in lines
    assert "gone: not followed: it is outside the screen" in lines
    assert any(line.startswith("spinner:") and "lost at +16ms" in line for line in lines)


async def test_a_timeline_says_under_the_steps_what_came_while_each_played(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SIM_MIRROR_CRASH_REPORTS_DIR", str(tmp_path / "reports"))
    r = await rigged(tmp_path, scripted(lambda n: scene(0, 0)))
    played = await use(r, {"steps": [{"pause": 10}], "settle_ms": 100, "evidence": False, "timeline": True})
    assert "\nstep 1: nothing" in said(played) and "timeline: the device's errors and faults" in said(played)
    measured = await use(r, {"settle_ms": 100, "evidence": False, "timeline": {"filter": "error"}})
    assert said(measured).endswith("by step\nstep 1: nothing")
    refused = await use(r, {"timeline": "yes"})
    assert refused["isError"] is True and said(refused).startswith("no step was played: timeline is true")


async def test_web_timings_measure_the_page_in_front_and_say_what_webkit_does_not_report(tmp_path: Path) -> None:
    front = PageInfo("PID:34/1", "Shop", "com.example.shop", 34, "Cart", "about:blank", True)
    web = CannedWeb([front], {"frames_begin": {"kinds": []}, "frames_end": {"frames": [16.7] * 20, "kinds": []}})
    r = await rigged(tmp_path, scripted(lambda n: scene(0, 0)))
    actions = AgentActions(r.rig.manager, r.rig.config, clock=r.rig.clock, sleep=r.sleep, web=web)
    measured = await use(
        r,
        {"settle_ms": 100, "evidence": False, "web_timings": True, "expect": [{"max_long_task_ms": 50}]},
        actions=actions,
    )
    timings = measured["structuredContent"]["timings"]
    assert [t["source"] for t in timings] == ["web"] and timings[0]["frames"] == 20
    assert timings[0]["unmeasured"] == ["layout_shifts", "long_tasks"]
    assert "web could not see long tasks" in said(measured)
    refused = await use(r, {"web_timings": True})
    assert refused["isError"] is True and "reads none" in said(refused)
    wrong = await use(r, {"web_timings": "yes"}, actions=actions)
    assert wrong["isError"] is True and "web_timings" in said(wrong)


async def test_a_timeline_watches_the_page_in_front_s_console(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIM_MIRROR_CRASH_REPORTS_DIR", str(tmp_path / "reports"))
    front = PageInfo("PID:34/1", "Shop", "com.example.shop", 34, "Cart", "about:blank", True)
    web = CannedWeb([front])
    r = await rigged(tmp_path, scripted(lambda n: scene(0, 0)))
    actions = AgentActions(r.rig.manager, r.rig.config, clock=r.rig.clock, sleep=r.sleep, web=web)
    await use(r, {"settle_ms": 100, "evidence": False, "timeline": True}, actions=actions)
    assert isinstance(r.instance.web_console, WatchedConsole) and r.instance.udid in web.watches
