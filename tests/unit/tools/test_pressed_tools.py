# SPDX-License-Identifier: Apache-2.0
"""A held press through the tools: `sim_act`'s answer carries its pictures, `sim_screenshot`'s ``press`` takes its
pictures while a finger is held, and both are calls that drive the device."""

from __future__ import annotations

import base64
import dataclasses
from collections.abc import AsyncIterable
from pathlib import Path
from typing import Any

from sim_mirror.connectors.base import Capability, HidEvent
from sim_mirror.core.actions import AgentActions
from sim_mirror.core.drivers import changes_device
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FakeConnector, no_wait
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.tools.context import ToolContext
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result

REGISTRY = ToolRegistry()
CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude · notes")
REST = picture()
PRESSED = picture(boxes=[(0, 100, 160, 40, 0)])


class Batching:
    async def hid(self, events: AsyncIterable[HidEvent]) -> None:  # pragma: no cover - never played
        raise AssertionError


def rigged(tmp_path: Path) -> tuple[DeviceRig, PictureEngine]:
    engine = PictureEngine([REST, PRESSED])
    return DeviceRig(tmp_path, idb=FakeConnector("idb", engine=engine)), engine


async def use(rig: DeviceRig, tool: str, arguments: dict[str, Any], actions: AgentActions | None = None) -> Result:
    ctx = ToolContext(
        manager=rig.manager,
        actions=actions or AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait),
        caller=CALLER,
        config=rig.config.get(CALLER.scope),
        copy=rig.copy,
        sleep=no_wait,
    )
    return await REGISTRY.call(tool, arguments, dataclasses.replace(ctx))


def said(result: Result) -> str:
    return str(result["content"][0]["text"])


def test_a_screenshot_drives_the_device_only_while_it_holds_a_finger_down() -> None:
    assert changes_device("sim_screenshot", {"press": "e2"})
    assert not changes_device("sim_screenshot", {"press": None})
    assert not changes_device("sim_screenshot", {}) and not changes_device("sim_screenshot", "press")


async def test_sim_act_answers_with_the_pressed_pictures(tmp_path: Path) -> None:
    rig, _ = rigged(tmp_path)
    result = await use(rig, "sim_act", {"steps": [{"press": [100, 300], "hold_ms": 200, "capture": True}]})
    assert result["isError"] is False, said(result)
    data = result["structuredContent"]
    assert data["pressed"][0]["step"] == 1 and data["pressed"][0]["hold_ms"] == 200
    images = result["content"][1:]
    assert [image["mimeType"] for image in images] == ["image/jpeg", "image/png"]
    assert base64.b64decode(images[0]["data"]) == PRESSED


async def test_sim_act_without_a_held_press_carries_no_pictures(tmp_path: Path) -> None:
    rig, _ = rigged(tmp_path)
    result = await use(rig, "sim_act", {"steps": [{"press": [100, 300], "hold_ms": 50}], "snapshot": "none"})
    assert result["structuredContent"]["pressed"][0]["pictures"] == 0
    assert len(result["content"]) == 1


async def test_a_screenshot_while_a_finger_is_held_on_a_ref_is_cut_to_its_region(tmp_path: Path) -> None:
    rig, engine = rigged(tmp_path)
    actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait)
    await use(rig, "sim_snapshot", {"mode": "full"}, actions)
    result = await use(rig, "sim_screenshot", {"press": "e2", "region": {"view": "e2"}, "width": 400}, actions)
    assert result["isError"] is False, said(result)
    lines = said(result).splitlines()
    assert lines[0].startswith("1 frame · ") and "shows 370x52pt at (16,293.33)" in lines[0]
    assert lines[1].startswith("ok press e2 ") and " held 300ms and captured" in lines[1]
    # The whole screen is pictured wide enough that the region alone is 400 pixels across.
    assert {width for width, _, _ in engine.screenshots} == {round(400 * 402 / 370)}
    assert len(result["content"]) == 2


async def test_a_screenshot_while_a_finger_is_held_on_a_point_is_the_whole_screen(tmp_path: Path) -> None:
    rig, _ = rigged(tmp_path)
    result = await use(
        rig, "sim_screenshot", {"press": [100, 300], "hold_ms": 100, "frames": 2, "interval_ms": 50, "confirm": True}
    )
    assert result["isError"] is False, said(result)
    assert said(result).startswith("2 frames · 160x348px · shows 402x874pt")
    assert len(result["content"]) == 3


async def test_a_held_screenshot_that_cannot_hold_or_find_its_target_says_why(tmp_path: Path) -> None:
    rig, _ = rigged(tmp_path)
    refused = await use(rig, "sim_screenshot", {"press": [10, 10], "hold_ms": 9000})
    assert refused["isError"] is True and said(refused).startswith("nothing was pressed: step 1: hold_ms")
    missing = await use(rig, "sim_screenshot", {"press": "e999"})
    assert missing["isError"] is True and "error step 1: e999" in said(missing)
    actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait)
    actions._sink = lambda instance: Batching()  # type: ignore[method-assign,assignment,return-value]
    batched = await use(rig, "sim_screenshot", {"press": [10, 10]}, actions)
    assert batched["isError"] is True and "plays a touch whole" in said(batched)


async def test_a_held_screenshot_on_a_device_that_cannot_be_touched_is_refused(tmp_path: Path) -> None:
    rig, _ = rigged(tmp_path)
    instance = await rig.up()
    instance.capabilities = frozenset({Capability.SCREENSHOT})
    result = await use(rig, "sim_screenshot", {"press": [10, 10]})
    assert result["isError"] is True and "sim_screenshot's press needs" in said(result)
