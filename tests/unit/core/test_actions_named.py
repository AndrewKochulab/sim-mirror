# SPDX-License-Identifier: Apache-2.0
"""A step that names what it touches: by its whole name and its kind, on the screen as it is when the step plays."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.core.actions import TARGET_KINDS, Acted, ActionError, AgentActions, by_name, check_steps
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.refusals import ObserveGuard
from sim_mirror.core.things import Spot, things
from sim_mirror.flows.model import Target
from sim_mirror.perception.model import PIXELS, WEB, ElementNode, Frame, Modal, ScreenTree
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FULL_CONTROL, SCREEN, FakeConnector, FakeEngine
from sim_mirror.testing.rig import DeviceRig, scope

CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude Code")


def node(
    kind: str,
    label: str,
    y: float,
    *children: dict[str, Any],
    x: float = 0,
    w: float = 400,
    h: float = 40,
    **more: Any,
) -> dict[str, Any]:
    frame = {"x": x, "y": y, "width": w, "height": h}
    return {"type": kind, "label": label, "frame": frame, "children": list(children), **more}


def row(name: str, y: float) -> dict[str, Any]:
    words, delete = node("StaticText", name, y + 10, x=10, w=100, h=20), node("Button", "Delete", y, x=300, w=80)
    return node("Group", "", y, words, delete)


NOTES = {
    "elements": [
        node(
            "Application", "Notes", 0,
            node("Heading", "Notes", 60),
            node("Button", "New note", 60, x=340, w=60, identifier="new"),
            node("TextField", "Title", 120, value="Milk"),
            node("Table", "Kept", 200, row("Milk", 200), row("Bread", 260), h=300),
            node("Switch", "Wi-Fi", 700, value="1"),
            h=874, w=402,
        )
    ]
}  # fmt: skip


class Bench:
    def __init__(self, rig: DeviceRig, instance: DeviceInstance) -> None:
        self.rig, self.instance = rig, instance
        self.actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=self.sleep)

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.now += seconds
        await asyncio.sleep(0)

    @property
    def engine(self) -> FakeEngine:
        return self.rig.idb.engine

    async def act(self, *steps: Any, **more: Any) -> Acted:
        return await self.actions.perform(self.instance, CALLER, list(steps), snapshot="none", **more)

    def touched(self) -> list[tuple[int, int]]:
        """Where a finger went down since this was last asked."""
        downs = [event for event in self.engine.hid_events if (event.kind, event.phase) == ("touch", "down")]
        at = [(round(event.x), round(event.y)) for event in downs]
        self.engine.hid_events.clear()
        return at


async def bench(tmp_path: Path, document: dict[str, Any] = NOTES, **more: Any) -> Bench:
    engine = FakeEngine()
    engine.document = document
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=engine, **more))
    return Bench(rig, await rig.up())


async def test_every_kind_of_step_takes_a_name(tmp_path: Path) -> None:
    here = await bench(tmp_path, capabilities=FULL_CONTROL)
    acted = await here.act(
        {"tap": {"button": "New note"}},
        {"tap": {"id": "new"}, "count": 2},
        {"long_press": {"text": "Bread"}},
        {"type": "Eggs", "into": {"field": "Title"}, "clear": True},
        {"swipe": {"from": {"list": "Kept"}, "direction": "up"}},
        {"swipe": {"from": {"text": "Bread"}, "to": {"text": "Milk"}}},
        {"drag": {"path": [{"text": "Milk"}, [200, 500], {"heading": "Notes"}]}},
        {"pinch": {"list": "Kept"}, "scale": 2},
    )
    assert not acted.failed, acted.text
    said = [step.said.split(" +")[0] for step in acted.played]
    assert said[0] == 'tap e1 "New note" (370,80)' and said[1] == 'double tap e1 "New note" (370,80)'
    assert said[2].startswith("long press e") and '"Bread" (60,280)' in said[2]
    assert said[3].startswith('type "Eggs" into e2 "Title" (200,140)')
    assert said[4].startswith("swipe (200,350) →"), "a list is swiped from its middle"
    assert '"Bread" (60,280) → (60,220)' in said[5] and said[6].startswith("drag (60,220) → (200,80)")
    assert said[7].startswith("pinch (200,350) apart")


async def test_a_mouse_s_steps_and_a_held_press_take_a_name_too() -> None:
    save = {"button": "Save"}
    steps: list[Any] = [
        {"right_click": save, "item": "Copy"}, {"hover": save}, {"scroll": {"at": save, "dx": 0, "dy": 9}},
        {"press": save, "hold_ms": 400},
    ]  # fmt: skip
    assert [kind for kind, _what, _step in check_steps(steps)] == ["right_click", "hover", "scroll", "press"]
    with pytest.raises(ActionError, match="press takes one of"):
        check_steps([{"press": save}])


async def test_two_with_one_name_are_refused_and_both_are_told_apart(tmp_path: Path) -> None:
    here = await bench(tmp_path)
    acted = await here.act({"tap": {"button": "Delete"}})
    assert acted.failed and here.touched() == [], "nothing was pressed"
    [step] = acted.played
    assert step.said.startswith("2 things are button “Delete”: button “Delete” at 340,220, button “Delete” at 340,280")
    assert step.said.endswith('say which with "in" or "near", or with "nth"')
    assert step.to_json()["refused"]["code"] == "several"
    assert step.to_json()["refused"]["alike"] == [
        {"kind": "button", "name": "Delete", "x": 340, "y": 220},
        {"kind": "button", "name": "Delete", "x": 340, "y": 280},
    ]
    for which in ({"in": "Bread"}, {"near": "Bread"}, {"nth": 2}, {"in": {"group": True, "near": "Bread"}}):
        assert not (await here.act({"tap": {"button": "Delete", **which}})).failed, which
        assert here.touched() == [(340, 280)], which


async def test_none_says_so_after_looking_again(tmp_path: Path) -> None:
    here = await bench(tmp_path)
    await here.actions.read(here.instance, CALLER, 120)
    acted = await here.act({"tap": {"button": "Save"}})
    assert acted.played[0].code == "not_found" and "there is no button “Save” (#" in acted.played[0].said
    # What came since the last look is found in a new one.
    here.engine.document = {"elements": [node("Button", "Save", 400)]}
    assert not (await here.act({"tap": {"button": "Save"}})).failed and here.touched() == [(200, 420)]
    lost = await here.act({"tap": {"button": "Save", "in": {"dialog": "Rename"}}})
    assert "there is no dialog “Rename” to look in" in lost.played[0].said


async def test_a_name_is_looked_for_in_all_of_the_screen_and_not_only_in_what_was_listed(tmp_path: Path) -> None:
    here = await bench(tmp_path)
    listed = await here.actions.read(here.instance, CALLER, 1)
    assert len(listed.elements) == 1
    acted = await here.act({"tap": {"switch": "Wi-Fi"}}, max_elements=1)
    assert not acted.failed and here.touched() == [(200, 720)] and "tap (200,720)" in acted.played[0].said
    two = await here.act({"tap": {"button": "Delete"}}, max_elements=4)
    assert two.played[0].code == "several", "the second was past what is listed"


async def test_what_is_behind_a_bar_the_keyboard_or_an_open_window_is_not_pressed(tmp_path: Path) -> None:
    bar = {"elements": [node("Button", "Save", 800), node("TabBar", "Tab Bar", 790, h=84)]}
    here = await bench(tmp_path / "bar", bar)
    covered = await here.act({"tap": {"button": "Save"}})
    assert covered.played[0].code == "covered" and "button “Save” is covered by tab bar" in covered.played[0].said
    sheet = {
        "elements": [
            node("Button", "Save", 100),
            node("Button", "Done", 420),
            node("Sheet", "Rename", 400, node("Button", "Save", 500), h=400),
        ]
    }
    here = await bench(tmp_path / "sheet", sheet)
    assert not (await here.act({"tap": {"button": "Save", "in": {"dialog": "Rename"}}})).failed
    assert here.touched() == [(200, 520)]
    behind = await here.act({"tap": {"button": "Done"}})
    assert "button “Done” is covered by dialog “Rename”" in behind.played[0].said
    assert (await here.act({"tap": {"button": "Save"}})).played[0].code == "several", "what is beside it can be pressed"
    here.engine.document = {**sheet, "modal": {"type": "Sheet", "label": "Rename"}}
    assert not (await here.act({"tap": {"button": "Save"}})).failed, "and not while it stops the rest"
    assert here.touched() == [(200, 520)]


@pytest.mark.parametrize("name", ["Зберегти нотатку", "حفظ الملاحظة", "保存备忘录"])
async def test_a_name_in_any_language_and_the_words_read_from_the_pixels(tmp_path: Path, name: str) -> None:
    here = await bench(tmp_path, {"elements": [node("Button", name, 100), node("Button", f"{name} 2", 200)]})
    assert not (await here.act({"tap": {"button": name}})).failed and here.touched() == [(200, 120)]
    seen = ElementNode(role="StaticText", label=name, frame=Frame(10, 300, 100, 20), source=PIXELS)
    page = ElementNode(role="Link", label=name, frame=Frame(10, 400, 100, 20), source=WEB)
    found = things(ScreenTree((seen, page)), SCREEN)
    assert [(thing.kind, thing.name, thing.key) for thing in found] == [
        ("text", name, Spot(60, 310)), ("link", name, Spot(60, 410)),
    ]  # fmt: skip


async def test_observe_mode_holds_a_name_to_what_it_holds_a_ref_to(tmp_path: Path) -> None:
    here = await bench(tmp_path)
    guard = ObserveGuard.of(True, "delete, save", confirmed=False)
    acted = await here.act({"tap": {"button": "Delete", "in": "Milk"}}, guard=guard)
    assert acted.played[0].code == "not_allowed" and here.touched() == []


async def test_what_only_holds_the_rest_is_swiped_and_never_tapped(tmp_path: Path) -> None:
    here = await bench(tmp_path)
    acted = await here.act({"tap": {"list": "Kept"}})
    assert "list “Kept” at 200,350 only holds other things: name one of them" in acted.played[0].said


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ({}, "it names one kind. Kinds: button, field"),
        ({"button": "Save", "link": "Save"}, "it names one kind"),
        ({"knob": "Save"}, '"knob" is not a kind'),
        ({"button": "Save", "at": 1}, '"at" is not a kind'),
        ({"button": " "}, "a button is named by its whole name, or true"),
        ({"button": 7}, "a button is named by its whole name"),
        ({"button": "Save", "near": 7}, "near is words"),
        ({"button": "Save", "nth": 0}, "nth is which of several, from 1 to 99"),
        ({"button": "Save", "nth": True}, "nth is which"),
        ({"button": "Save", "in": 7}, "in is words the row or group holds"),
        ({"button": "Save", "in": {"row": "Milk", "in": "Kept"}}, "in is words"),
        ({"button": "Save", "in": {"shelf": "Milk"}}, '"shelf" is not a kind'),
    ],
)
def test_a_name_asked_for_wrongly_is_refused_before_anything_plays(target: Any, message: str) -> None:
    with pytest.raises(ActionError) as refused:
        check_steps([{"tap": [1, 2]}, {"tap": target}])
    assert message in str(refused.value) and str(refused.value).startswith("step 2: ")


def test_a_target_s_words() -> None:
    assert by_name({"dialog": True}) == (Target("", "dialog"), None)
    assert by_name({"button": "Save…", "near": "Title", "nth": 2, "in": {"row": "Milk", "nth": 1}}) == (
        Target("Save…", "button", "Title", 2), Target("Milk", "row", nth=1),
    )  # fmt: skip
    assert "beside" not in TARGET_KINDS and "id" in TARGET_KINDS


def test_a_tree_s_things_say_how_they_stand_and_what_they_are_in() -> None:
    def leaf(role: str, label: str = "", y: float = 100, **more: Any) -> ElementNode:
        return ElementNode(role=role, label=label, frame=Frame(0, y, 100, 40), **more)

    switches = (leaf("Switch", "Wi-Fi", value="1"), leaf("Toggle", "Sound", value="off"))
    tree = ScreenTree(
        (
            ElementNode(role="Window", children=switches),
            leaf("Tab", "Home", traits=("Selected",)),
            leaf("Tab", "Search"),
            leaf("Cell", "Milk", traits=("Selected",), identifier="milk"),
            leaf("Button", "Send", disabled=True),
            leaf("CheckBox", "Agree", value="mixed"),
            leaf("Button", "Gone", y=5000, identifier="gone"),
            leaf("Image"),
            ElementNode(role="Other", label="Nowhere"),
            leaf("Alert", "Sure?"),
        ),
        Modal("Sure?"),
    )  # fmt: skip
    found = things(tree, SCREEN)
    assert [(thing.kind, thing.name, thing.on, thing.held) for thing in found] == [
        ("group", "", None, False), ("switch", "Wi-Fi", True, False), ("switch", "Sound", False, False),
        ("tab", "Home", True, False), ("tab", "Search", False, False), ("cell", "Milk", True, False),
        ("button", "Send", None, True), ("checkbox", "Agree", None, False), ("group", "", None, False),
        ("group", "", None, False), ("group", "Nowhere", None, False), ("alert", "Sure?", None, False),
    ]  # fmt: skip
    assert [thing.inside for thing in found[:4]] == [None, 0, 0, None] and found[5].id == "milk"
    assert found[8].id == "" and found[8].key is None, "what is off the screen is not found by anything"
    assert found[1].covered == "alert “Sure?”" and found[-1].covered is None and found[7].value == "mixed"
