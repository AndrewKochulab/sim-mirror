# SPDX-License-Identifier: Apache-2.0
"""A snapshot read from the page in front: its elements placed on the screen, and nothing -- or why -- when the page
cannot be read."""

from __future__ import annotations

from sim_mirror.connectors.base import Screen
from sim_mirror.perception.model import WEB
from sim_mirror.testing.web import CannedWeb, ShotSource, square_shot
from sim_mirror.web.content import Device
from sim_mirror.web.geometry import Layout
from sim_mirror.web.page import PageInfo, WebInspectorError
from sim_mirror.web.reader import WebContentReader, web_lines

SCREEN = Screen(1206, 2622, 402, 874, 3.0)
DEVICE = Device("SIM-1", "simulator")
FRONT = PageInfo("PID:34/1", "Shop", "", 34, "", "", True)
BEHIND = PageInfo("PID:12/1", "Notes", "", 12, "", "")
ELEMENTS = {
    "viewport": {"iw": 402, "ih": 778},
    "elements": [
        {"kind": "Button", "label": "More", "id": "more", "rect": {"x": 16, "y": 141, "w": 43, "h": 24}},
        {
            "kind": "TextField",
            "label": "Name",
            "value": "Ana",
            "disabled": True,
            "rect": {"x": 16, "y": 200, "w": 200, "h": 30},
        },
        {"kind": "StaticText", "label": "no place"},
        "nonsense",
    ],
}


def reader(web: CannedWeb) -> WebContentReader:
    return WebContentReader(web, DEVICE, ShotSource([square_shot(402, 874)]), SCREEN)


async def test_the_page_in_front_reads_as_its_elements_where_they_are_on_the_screen() -> None:
    web = CannedWeb([FRONT, BEHIND], {"elements": ELEMENTS}, placed=Layout(0, 62, 1.0))
    tree = await reader(web).read()
    nodes = list(tree.walk())
    assert [(n.role, n.label, n.identifier, n.value, n.disabled, n.source) for n in nodes] == [
        ("Button", "More", "more", "", False, WEB),
        ("TextField", "Name", "", "Ana", True, WEB),
    ]
    assert nodes[0].frame is not None and (nodes[0].frame.x, nodes[0].frame.y) == (16, 203)
    assert tree.notes == (web_lines(2, "Shop"),) and web.ran == [("elements", {"max_nodes": 150})] and web.closed == 1


async def test_nothing_is_said_without_a_page_in_front_and_why_when_it_could_not_be_read() -> None:
    assert (await reader(CannedWeb(WebInspectorError("no socket"))).read()).roots == ()
    assert (await reader(CannedWeb([BEHIND])).read()).roots == ()
    for web in (
        CannedWeb([FRONT], open_error=WebInspectorError("busy")),
        CannedWeb([FRONT], {"elements": ELEMENTS}, layout_error=WebInspectorError("not seen")),
        CannedWeb([FRONT], {"elements": WebInspectorError("threw")}),
        CannedWeb([FRONT], {"elements": None}),
    ):
        tree = await reader(web).read()
        assert tree.roots == () and tree.notes[0].startswith("the web content in front could not be read")


async def test_a_page_with_no_element_says_nothing_and_a_turned_one_is_read_turned() -> None:
    web = CannedWeb([FRONT], {"elements": {"viewport": {"iw": 402, "ih": 778}, "elements": []}})
    assert (await reader(web).read()).notes == ()

    async def turned() -> str:
        return "landscape_left"

    tree = await reader(CannedWeb([FRONT], {"elements": ELEMENTS})).read_in(turned())  # type: ignore[arg-type]
    assert tree.orientation == "landscape_left" and web_lines(1, "A").startswith("1 line was")
