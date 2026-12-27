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
from sim_mirror.web.reader import NO_PAGE, OTHER_VIEW, WebContentReader, web_lines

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
    # An app in front with no page of its own to inspect: how one is opened, whatever another app shows.
    nothing = await reader(CannedWeb([BEHIND])).read()
    assert nothing.roots == () and nothing.notes == (NO_PAGE,)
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


def found(*elements: dict[str, object], w: int = 402, h: int = 778, **more: object) -> dict[str, object]:
    return {"viewport": {"iw": w, "ih": h, **more}, "elements": list(elements)}


def el(kind: str, label: str, y: int, at: object = -1, **more: object) -> dict[str, object]:
    return {"kind": kind, "label": label, "in": at, "rect": {"x": 0, "y": y, "w": 100, "h": 20}, **more}


async def test_each_element_stands_in_what_the_page_says_and_says_how_it_is() -> None:
    elements = found(
        el("Dialog", "Rename", 0),
        {"kind": "Group", "label": "no place", "in": 0},
        el("Tab", "All", 10, 1, selected=True),
        el("TextField", "Name", 40, 0, editing=True, covered="the page"),
        el("Button", "Out", 90, 9),
        el("Button", "Odd", 120, "x"),
    )
    [dialog, out, odd] = (await reader(CannedWeb([FRONT], {"elements": elements})).read()).roots
    # What has no place is left out, and what is in it stands in the nearest that has one.
    assert [child.label for child in dialog.children] == ["All", "Name"] and (out.label, odd.label) == ("Out", "Odd")
    assert dialog.children[0].traits == ("Selected",) and dialog.children[1].traits == ("IsEditing",)
    assert dialog.children[1].covered == "the page"


async def test_every_page_shown_is_read_and_one_under_another_is_covered_or_left_out() -> None:
    second, third = (
        PageInfo("PID:34/2", "Shop", "", 34, "", "", True),
        PageInfo("PID:34/3", "Shop", "", 34, "", "", True),
    )
    web = CannedWeb(
        [FRONT, second, third],
        {
            "elements PID:34/1": found(el("Button", "Top", 0), el("Button", "Low", 700)),
            "elements PID:34/2": found(el("Button", "Sheet", 10), h=200, shown=True),
            "elements PID:34/3": found(el("Button", "Not shown", 10), shown=False),
        },
        placed=Layout(0, 62, 1.0),
    )
    web.placed_by[second.id] = Layout(0, 640, 1.0)
    tree = await reader(web).read()
    assert [(node.label, node.covered) for node in tree.walk()] == [("Top", ""), ("Low", OTHER_VIEW), ("Sheet", "")]
    assert tree.notes == (web_lines(3, "Shop"),) and web.closed == 3
    # One that cannot be read does not keep the others from it.
    web.answers["elements PID:34/2"] = WebInspectorError("threw")
    assert (await reader(web).read()).notes == (web_lines(2, "Shop"), "1 more page of Shop could not be read: threw")
    web.answers["elements PID:34/3"] = WebInspectorError("gone")
    assert (await reader(web).read()).notes[1] == "2 more pages of Shop could not be read: threw"
