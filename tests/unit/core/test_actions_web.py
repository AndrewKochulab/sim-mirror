# SPDX-License-Identifier: Apache-2.0
"""An app made of web pages: its page's own elements are found and pressed by name, also behind a keyboard, on a screen
whose accessibility says nothing of the app."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from tests.unit.core.test_actions_named import CALLER, node

from sim_mirror.core.actions import Acted, AgentActions
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.perception.readers import ACCESSIBILITY_SAID_NOTHING_WEB, ONLY_THE_KEYBOARD
from sim_mirror.testing.fakes import FULL_CONTROL, FakeConnector, FakeEngine
from sim_mirror.testing.rig import DeviceRig
from sim_mirror.testing.web import CannedWeb
from sim_mirror.web.geometry import Layout
from sim_mirror.web.page import PageInfo
from sim_mirror.web.reader import NO_PAGE

SHOP = PageInfo("PID:34/1", "Shop", "com.example.shop", 34, "", "", True)
SHEET = PageInfo("PID:34/2", "Shop", "com.example.shop", 34, "", "", True)
KEYS = [
    node("Button", letter, 640, x=40 * at, w=38, traits=["KeyboardKey"]) for at, letter in enumerate("qwertyuio")
] + [node("Button", "return", 800, x=300, w=98, traits=["KeyboardKey"]), node("Button", "Done", 596, x=330, w=60)]
SILENT = {"elements": [node("Application", "Shop", 0, h=874, w=402)]}
TYPING = {"elements": [node("Application", "Shop", 0, h=874, w=402), *KEYS]}


def el(kind: str, label: str, y: float, at: int = -1, **more: Any) -> dict[str, Any]:
    """An element as the page's script answers it, in CSS pixels."""
    rect = {"x": more.pop("x", 0), "y": y, "w": more.pop("w", 402), "h": more.pop("h", 40)}
    return {"kind": kind, "label": label, "rect": rect, "in": at, "value": "", "id": "", **more}


def page(*elements: dict[str, Any], w: int = 402, h: int = 812, shown: bool = True) -> dict[str, Any]:
    return {"viewport": {"iw": w, "ih": h, "shown": shown}, "elements": list(elements)}


CART = page(
    el("Heading", "Cart", 0),
    el("TextField", "Coupon", 50, value="SPRING", editing=True),
    el("CollectionView", "", 100, h=160),
    el("ListItem", "", 100, 2, h=80),
    el("StaticText", "Milk", 100, 3, w=200),
    el("Button", "Remove", 100, 3, x=300, w=100),
    el("ListItem", "", 180, 2, h=80),
    el("StaticText", "Bread", 180, 6, w=200),
    el("Button", "Remove", 180, 6, x=300, w=100),
    el("Switch", "Gift wrap", 300, value="1"),
    el("Button", "Help", 350, covered="dialog “Rename”"),
    el("Button", "Pay", 700, id="pay"),
)


class Bench:
    def __init__(self, rig: DeviceRig, instance: DeviceInstance, web: CannedWeb) -> None:
        self.rig, self.instance = rig, instance
        self.actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=self.sleep, web=web)

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.advance(seconds)
        await asyncio.sleep(0)

    async def act(self, *steps: Any) -> Acted:
        return await self.actions.perform(self.instance, CALLER, list(steps), snapshot="none")

    async def read(self) -> str:
        return (await self.actions.read(self.instance, CALLER, 120)).text()

    def touched(self) -> list[tuple[int, int]]:
        downs = [event for event in self.rig.idb.engine.hid_events if (event.kind, event.phase) == ("touch", "down")]
        self.rig.idb.engine.hid_events.clear()
        return [(round(event.x), round(event.y)) for event in downs]


async def bench(tmp_path: Path, document: dict[str, Any], web: CannedWeb) -> Bench:
    engine = FakeEngine()
    engine.document = document
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=engine, capabilities=FULL_CONTROL))
    return Bench(rig, await rig.up(), web)


async def test_a_page_s_own_elements_are_found_and_pressed_by_name(tmp_path: Path) -> None:
    here = await bench(tmp_path, SILENT, CannedWeb([SHOP], {"elements": CART}))
    assert ACCESSIBILITY_SAID_NOTHING_WEB in await here.read()
    # The page begins 62 points down; which *Remove* is said by the row it stands in.
    acted = await here.act(
        {"tap": {"button": "Remove", "in": "Bread"}},
        {"tap": {"field": "Coupon"}},
        {"tap": {"id": "pay"}},
        {"expect": [{"on": {"switch": "Gift wrap"}}, {"count": 2, "of": {"row": True}}, {"gone": {"dialog": True}}]},
    )
    assert not acted.failed, acted.text
    assert here.touched() == [(350, 262), (201, 132), (201, 782)]
    two = await here.act({"tap": {"button": "Remove"}})
    assert two.failed and two.played[0].code == "several" and len(two.played[0].alike) == 2
    behind = await here.act({"tap": {"button": "Help"}})
    assert behind.played[0].code == "covered" and "is covered by dialog “Rename”" in behind.played[0].said


async def test_the_page_behind_a_keyboard_is_still_read_and_what_is_under_the_keys_is_not_pressed(
    tmp_path: Path,
) -> None:
    here = await bench(tmp_path, TYPING, CannedWeb([SHOP], {"elements": CART}))
    said = await here.read()
    assert ONLY_THE_KEYBOARD in said and 'field "Coupon"' in said and '"Milk"' in said
    # Before, the keys were all there was.
    acted = await here.act({"tap": {"button": "Remove", "in": "Milk"}}, {"tap": {"button": "return"}})
    assert not acted.failed, acted.text
    assert here.touched() == [(350, 182), (349, 820)]
    pay = await here.act({"tap": {"button": "Pay"}})
    assert pay.failed and pay.played[0].code == "covered" and "keyboard" in pay.played[0].said
    assert here.touched() == []


async def test_an_app_that_speaks_for_itself_is_not_read_twice_for_its_keyboard(tmp_path: Path) -> None:
    web = CannedWeb([SHOP], {"elements": CART})
    spoken = {"elements": [*TYPING["elements"], node("TextField", "Note", 200)]}
    here = await bench(tmp_path, spoken, web)
    assert "Milk" not in await here.read() and web.ran == []


async def test_a_page_that_is_not_inspectable_says_how_a_test_build_is_opened(tmp_path: Path) -> None:
    for document in (SILENT, TYPING):
        here = await bench(tmp_path / str(len(document["elements"])), document, CannedWeb([]))
        assert NO_PAGE in await here.read() and "webView.isInspectable = true" in NO_PAGE
        acted = await here.act({"tap": {"button": "Pay"}})
        assert acted.failed and acted.played[0].code == "not_found"
        assert "webView.isInspectable = true" in acted.played[0].said and here.touched() == []


async def test_two_web_views_are_both_read_and_what_is_under_the_smaller_is_behind_it(tmp_path: Path) -> None:
    sheet = page(el("Button", "Apply", 10), el("Button", "Close", 200), h=300)
    web = CannedWeb([SHOP, SHEET], {"elements PID:34/1": CART, "elements PID:34/2": sheet})
    web.placed_by["PID:34/2"] = Layout(0, 574, 1.0)
    here = await bench(tmp_path, SILENT, web)
    said = await here.read()
    assert '"Milk"' in said and '"Apply"' in said and "11 lines were read" in said
    acted = await here.act({"tap": {"button": "Apply"}}, {"tap": {"button": "Remove", "in": "Milk"}})
    assert not acted.failed and here.touched() == [(201, 604), (350, 182)]
    pay = await here.act({"tap": {"button": "Pay"}})
    assert pay.played[0].code == "covered" and "another web view" in pay.played[0].said
