# SPDX-License-Identifier: Apache-2.0
"""A held press in an agent's steps: checked before anything plays, refused where input cannot hold a finger, played
as a finger held while pictures are taken -- and the bounds of followed elements, read again and again."""

from __future__ import annotations

import asyncio
import copy
from collections.abc import AsyncIterable
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.connectors.base import ConnectorError, Crop, HidEvent
from sim_mirror.core.actions import ActionError, AgentActions, Gesture, check_steps
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.pressed import Held
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FakeConnector, fixture_json
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.rig import DeviceRig, scope

CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude")
SETTINGS = fixture_json("ax-settings-interactable.json")
REST = picture()
PRESSED = picture(boxes=[(0, 0, 160, 200, 0)])


class Rigged:
    def __init__(self, rig: DeviceRig, instance: DeviceInstance, engine: PictureEngine) -> None:
        self.rig, self.instance, self.engine = rig, instance, engine
        self.actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=self.sleep)

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.now += seconds
        await asyncio.sleep(0)


async def rigged(folder: Path, document: dict[str, Any] | None = None) -> Rigged:
    folder.mkdir(parents=True, exist_ok=True)
    engine = PictureEngine([REST, PRESSED], document=document)
    rig = DeviceRig(folder, idb=FakeConnector("idb", engine=engine))
    return Rigged(rig, await rig.up(), engine)


class Batching:
    """Input that plays a stroke whole."""

    async def hid(self, events: AsyncIterable[HidEvent]) -> None:  # pragma: no cover - never played
        raise AssertionError


# -- checks ------------------------------------------------------------------------------------------------------


def test_a_held_press_is_checked_before_anything_plays() -> None:
    assert check_steps([{"press": "e2", "hold_ms": 200, "capture": True}])[0][0] == "press"
    assert check_steps([{"press": [10, 20], "capture": {"frames": 2}}])[0][0] == "press"
    with pytest.raises(ActionError, match="holds no modifier keys"):
        check_steps([{"press": "e2", "hold_ms": 200, "modifiers": ["shift"]}])
    with pytest.raises(ActionError, match="capture is true, or"):
        check_steps([{"press": "e2", "capture": "yes"}])
    with pytest.raises(ActionError, match="a target is a ref"):
        check_steps([{"press": {"x": 1}, "hold_ms": 100}])


# -- playing -----------------------------------------------------------------------------------------------------


async def test_a_held_press_on_a_ref_shows_its_pressed_state(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    await r.actions.snapshot(r.instance, CALLER, mode="full", max_elements=120)
    acted = await r.actions.perform(
        r.instance, CALLER, [{"pause": 0}, {"press": "e2", "hold_ms": 250, "capture": True}], snapshot="none"
    )
    assert not acted.failed, acted.text
    assert len(acted.pressed) == 1
    shown = acted.pressed[0]
    assert shown.step == 2 and shown.hold_ms == 250
    assert shown.named.startswith("e2 ")
    assert len(shown.pictures) == 1 and shown.rest is not None
    assert shown.element_changed is not None
    line = acted.text.splitlines()[1]
    assert line.startswith("ok press e2 ") and " held 250ms and captured +" in line
    assert "pressed picture at +" in line
    assert [event.phase for event in r.engine.hid_events] == ["down", "up"]


async def test_a_held_press_on_a_point_without_a_capture_only_holds(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    acted = await r.actions.perform(r.instance, CALLER, [{"press": [100, 200], "hold_ms": 100}], snapshot="none")
    assert not acted.failed, acted.text
    assert "held 100ms" in acted.text and "captured" not in acted.text
    assert len(acted.pressed) == 1 and acted.pressed[0].pictures == []
    assert acted.pressed[0].step == 1
    assert r.engine.looks == 0


async def test_a_ref_whose_bounds_cannot_be_read_is_pressed_by_its_point(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    await r.actions.snapshot(r.instance, CALLER, mode="full", max_elements=120)

    async def no_area(*args: Any, **kwargs: Any) -> Crop:
        raise ActionError("no visible bounds")

    r.actions.area = no_area  # type: ignore[method-assign]
    acted = await r.actions.perform(r.instance, CALLER, [{"press": "e2", "capture": True}], snapshot="none")
    assert not acted.failed, acted.text
    assert acted.pressed[0].element_changed is not None


async def test_a_held_press_is_refused_where_input_plays_a_touch_whole(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    r.actions._sink = lambda instance: Batching()  # type: ignore[method-assign,assignment,return-value]
    acted = await r.actions.perform(r.instance, CALLER, [{"press": [10, 10], "capture": True}], snapshot="none")
    assert acted.failed and acted.pressed == ()
    assert "error step 1: a pressed-state capture holds a finger down" in acted.text


async def test_a_held_gesture_played_alone_keeps_its_pictures_to_itself(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    held = Held(10.0, 10.0, 0, None, Crop(0.0, 0.0, 60.0, 60.0), "(10,10)")
    gesture = Gesture("long_press", "press (10,10) held 0ms", (), ((10.0, 10.0),), held=held)
    assert await r.actions._play(r.instance, CALLER, gesture, 0) == ""
    assert [event.phase for event in r.engine.hid_events] == ["down", "up"]


# -- bounds ------------------------------------------------------------------------------------------------------


async def test_followed_elements_are_read_again_and_again(tmp_path: Path) -> None:
    document = copy.deepcopy(SETTINGS)
    r = await rigged(tmp_path, document)
    # No snapshot yet: the screen is read for the refs; the reads that follow never replace it.
    read = await r.actions.bounds(r.instance, CALLER, ["e2"], 120)
    kept = r.actions._remembered(r.instance, CALLER).snapshot
    first = await read()
    assert r.actions._remembered(r.instance, CALLER).snapshot is kept
    assert isinstance(first["e2"], Crop)
    # The element moves: its bounds follow.
    node = document["elements"][0]["children"][2]
    node["frame"]["y"] += 40
    moved = await read()
    assert moved["e2"] is not None and first["e2"] is not None
    assert moved["e2"].y == pytest.approx(first["e2"].y + 40)
    # The element goes: None.
    label = node.get("label")
    document["elements"][0]["children"] = [n for n in document["elements"][0]["children"] if n.get("label") != label]
    assert (await read())["e2"] is None
    # A reading that fails is an ActionError.
    r.engine.accessibility_errors.append(ConnectorError("the helper went away"))
    with pytest.raises(ActionError, match="helper went away"):
        await read()


async def test_a_followed_element_with_no_bounds_is_none(tmp_path: Path) -> None:
    document = copy.deepcopy(SETTINGS)
    r = await rigged(tmp_path, document)
    await r.actions.snapshot(r.instance, CALLER, mode="full", max_elements=120)
    read = await r.actions.bounds(r.instance, CALLER, ["e2"], 120)
    del document["elements"][0]["children"][2]["frame"]
    assert (await read())["e2"] is None


async def test_bounds_of_refs_not_on_screen_are_refused(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    await r.actions.snapshot(r.instance, CALLER, mode="full", max_elements=120)
    with pytest.raises(ActionError, match="e999 not on screen now"):
        await r.actions.bounds(r.instance, CALLER, ["e2", "e999"], 120)
