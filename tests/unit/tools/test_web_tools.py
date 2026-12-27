# SPDX-License-Identifier: Apache-2.0
"""`sim_web` and `sim_audit` on a rigged simulator whose web content is canned: what each action reads and says, in
CSS pixels and in the interface's points, what is refused and why, and the findings of a screen."""

from __future__ import annotations

import base64
import copy
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sim_mirror.core.actions import AgentActions
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FakeConnector, FakeEngine, fixture_json, no_wait
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.testing.web import CannedWeb, square_shot
from sim_mirror.tools import web as web_tool
from sim_mirror.tools.context import ToolContext
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result, ToolRefused
from sim_mirror.web.console import WatchedConsole
from sim_mirror.web.content import NOT_INSPECTABLE, UNREACHED
from sim_mirror.web.geometry import Layout
from sim_mirror.web.page import ConsoleMessage, PageInfo, ScriptFailed, WebInspectorError

REGISTRY = ToolRegistry()
CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude · notes")
FRONT = PageInfo("PID:34/1", "Shop", "com.example.shop", 34, "Cart", "about:blank", True)
BEHIND = PageInfo("PID:12/1", "Notes", "", 12, "", "")
VIEWPORT = {"iw": 402, "ih": 778, "vs": 1}


def ax(*elements: dict[str, Any]) -> dict[str, Any]:
    """An accessibility document of the fixture's app holding `elements`."""
    document = copy.deepcopy(fixture_json("ax-settings-interactable.json"))
    document["elements"][0]["children"] = list(elements)
    return document


def ax_button(label: str | None, x: float, y: float, w: float, h: float, kind: str = "Button") -> dict[str, Any]:
    return {
        "children": [],
        "content_required": False,
        "custom_actions": [],
        "enabled": True,
        "frame": {"x": x, "y": y, "width": w, "height": h},
        "help": None,
        "identifier": None,
        "label": label,
        "pid": 1,
        "role_description": kind.lower(),
        "subrole": None,
        "title": None,
        "traits": [kind],
        "type": kind,
        "value": None,
    }


async def use(
    tmp_path: Path,
    tool: str,
    arguments: dict[str, Any],
    web: CannedWeb | None,
    *,
    document: dict[str, Any] | None = None,
    **settings: Any,
) -> Result:
    engine = FakeEngine(document=document) if document is not None else FakeEngine()
    engine.shot = square_shot(402, 874)
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=engine))
    if settings:
        rig.config.set(**settings)
    ctx = ToolContext(
        manager=rig.manager,
        actions=AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait, web=web),
        caller=CALLER,
        config=rig.config.get(CALLER.scope),
        copy=rig.copy,
        sleep=no_wait,
    )
    return await REGISTRY.call(tool, arguments, ctx)


def said(result: Result) -> str:
    return str(result["content"][0]["text"])


async def test_pages_lists_what_can_be_inspected_and_refuses_when_nothing_can(tmp_path: Path) -> None:
    result = await use(tmp_path, "sim_web", {"action": "pages"}, CannedWeb([FRONT, BEHIND]))
    assert said(result).splitlines() == [FRONT.line(), BEHIND.line()]
    assert result["structuredContent"]["pages"][0]["id"] == "PID:34/1"
    refused = await use(tmp_path, "sim_web", {"action": "pages"}, CannedWeb([]))
    assert refused["isError"] is True and said(refused) == NOT_INSPECTABLE


async def test_dom_gives_each_element_in_css_pixels_and_points_with_a_tap(tmp_path: Path) -> None:
    found = {
        "viewport": VIEWPORT,
        "matched": 1,
        "nodes": [
            {"depth": 0, "name": "body", "rect": {"x": 0, "y": 0, "w": 402, "h": 361}},
            {
                "depth": 1,
                "name": "p#tip",
                "text": "Pick a sample",
                "rect": {"x": 16, "y": 68, "w": 240, "h": 44},
                "clipped": {"scroll": [240, 110], "client": [240, 44]},
            },
            {
                "depth": 1,
                "name": "button#more",
                "label": "More",
                "control": True,
                "rect": {"x": 16, "y": 141, "w": 42.83, "h": 24},
            },
            {"depth": 1, "name": "div.bar", "position": "fixed", "visible": False, "folded": 3, "rect": None},
            "nonsense",
        ],
        "more": 4,
    }
    web = CannedWeb([FRONT], {"dom": found}, placed=Layout(0, 62, 1.0))
    result = await use(
        tmp_path, "sim_web", {"action": "dom", "selector": "body", "depth": 2, "max_nodes": 10, "hidden": True}, web
    )
    lines = said(result).splitlines()
    assert (
        lines[0] == 'page PID:34/1: Shop pid 34 (in front) "Cart" about:blank · viewport 402x778 css px · '
        "1 css px = 1pt, viewport at (0,62)"
    )
    assert lines[1] == "body css 0,0 402x361 · pt 0,62 402x361 · tap (201,242)"
    assert (
        lines[2] == '  p#tip "Pick a sample" css 16,68 240x44 · pt 16,130 240x44 · tap (136,152) '
        "clipped: scroll 240x110 > client 240x44"
    )
    assert lines[3] == '  button#more "More" css 16,141 42.83x24 · pt 16,203 42.83x24 · tap (37,215) control'
    assert lines[4] == "  div.bar css ? hidden fixed (+3 children)"
    assert lines[5] == "… 4 more elements not shown: raise max_nodes, or narrow selector"
    assert web.ran == [("dom", {"selector": "body", "depth": 2, "max_nodes": 10, "hidden": True})]
    assert result["structuredContent"]["layout"] == {"x": 0, "y": 62, "scale": 1.0, "flipped": False}


async def test_text_says_how_much_of_a_clamped_paragraph_is_hidden_and_where_its_last_glyph_is(tmp_path: Path) -> None:
    found = {
        "viewport": {**VIEWPORT, "vs": 0.5},
        "name": "p#tip",
        "path": "#tip",
        "text": "Pick a sample to look around.",
        "style": {
            "display": "-webkit-box",
            "overflow": "hidden",
            "textOverflow": "clip",
            "whiteSpace": "normal",
            "lineClamp": "2",
            "lineHeight": "22px",
        },
        "rect": {"x": 16, "y": 68, "w": 240, "h": 44},
        "clip": {"x": 16, "y": 68, "w": 240, "h": 44},
        "scroll": [250, 110],
        "client": [240, 44],
        "glyphs": 103,
        "hidden": 56,
        "lines": [
            {"text": "Pick a sample", "rect": {"x": 16, "y": 68, "w": 222.66, "h": 22}},
            {"text": "behind for good.", "rect": {"x": 16, "y": 156, "w": 125.59, "h": 22}, "hidden": True},
        ],
        "last": {"char": ".", "rect": {"x": 136, "y": 156, "w": 5.59, "h": 22}, "visible": False},
        "truncated": True,
    }
    result = await use(tmp_path, "sim_web", {"action": "text", "selector": "#tip"}, CannedWeb([FRONT], {"text": found}))
    text = said(result)
    assert "viewport 402x778 css px zoomed 0.5x" in text
    assert "line-clamp 2, line-height 22px" in text
    assert "scroll 250x110, client 240x44: 66px of content below the box, 10px across hidden" in text
    assert "103 glyphs, 56 outside the visible part (text cut short)" in text
    assert '  line 2 "behind for good." css 16,156 125.59x22 · pt 16,218 125.59x22 · tap (79,229) -- hidden' in text
    assert 'last glyph "." css 136,156 5.59x22 · pt 136,218 5.59x22 · tap (139,229) -- hidden' in text
    assert "only the first 4000 characters were measured" in text
    fits = {
        **found,
        "scroll": [240, 44],
        "hidden": 0,
        "lines": [],
        "last": {"char": "x", "rect": None, "visible": True},
        "truncated": False,
        "style": {},
    }
    text = said(
        await use(tmp_path, "sim_web", {"action": "text", "selector": "#tip"}, CannedWeb([FRONT], {"text": fits}))
    )
    assert ": all of it fits" in text and "line-clamp none" in text and "-- visible" in text


async def test_style_and_box_give_each_match_and_say_how_many_more_matched(tmp_path: Path) -> None:
    element = {"name": "button#more", "path": "#more", "rect": {"x": 16, "y": 141, "w": 43, "h": 24}}
    styled = {
        "viewport": VIEWPORT,
        "matched": 12,
        "elements": [{**element, "style": {"display": "inline-block", "z-index": ""}}],
    }
    web = CannedWeb([FRONT], {"style": styled})
    result = await use(
        tmp_path,
        "sim_web",
        {"action": "style", "selector": "button", "properties": ["display", "z-index"], "all": True},
        web,
    )
    assert "  display: inline-block" in said(result) and "  z-index: (not set)" in said(result)
    assert said(result).endswith("… 11 more match")
    assert web.ran == [("style", {"selector": "button", "properties": ["display", "z-index"], "all": True})]
    boxed = {
        "viewport": VIEWPORT,
        "matched": 1,
        "elements": [
            {
                **element,
                "scroll": [41, 22],
                "client": [41, 22],
                "offset": [43, 24],
                "scrolled": [0, 3.5],
                "position": "static",
                "overflow": "visible",
                "margin": "0px",
                "padding": "0px 6px",
                "border": "1px",
                "visible": False,
            }
        ],
    }
    text = said(
        await use(tmp_path, "sim_web", {"action": "box", "selector": "#more"}, CannedWeb([FRONT], {"box": boxed}))
    )
    assert "  scroll 41x22, client 41x22, offset 43x24, scrolled to 0,3.5, position static" in text
    assert text.endswith("border 1px, not shown")
    default = CannedWeb([FRONT], {"style": styled})
    await use(tmp_path, "sim_web", {"action": "style", "selector": "button"}, default)
    assert default.ran[0][1]["properties"] == list(web_tool.STYLE_DEFAULT)


async def test_a_selector_that_matches_nothing_and_a_page_that_cannot_be_read_are_refused(tmp_path: Path) -> None:
    result = await use(
        tmp_path, "sim_web", {"action": "box", "selector": "#nope"}, CannedWeb([FRONT], {"box": {"matched": 0}})
    )
    assert result["isError"] and said(result) == "nothing on the page matches '#nope'"
    thrown = CannedWeb([FRONT], {"box": ScriptFailed("the page's script threw: x")})
    result = await use(tmp_path, "sim_web", {"action": "box", "selector": "#a"}, thrown)
    assert said(result) == "the page's script threw: x" and thrown.closed == 1
    result = await use(tmp_path, "sim_web", {"action": "dom", "page": "Mail"}, CannedWeb([FRONT]))
    assert said(result).startswith("no inspectable page is 'Mail'")
    assert said(await use(tmp_path, "sim_web", {"action": "pages"}, None)) == "this SimMirror reads no web content"


async def test_a_page_that_could_not_be_found_on_the_screen_is_given_in_css_pixels(tmp_path: Path) -> None:
    found = {
        "viewport": VIEWPORT,
        "matched": 1,
        "nodes": [{"depth": 0, "name": "body", "rect": {"x": 0, "y": 0, "w": 10, "h": 10}}],
    }
    web = CannedWeb([FRONT], {"dom": found}, layout_error=WebInspectorError("the square was not seen"))
    text = said(await use(tmp_path, "sim_web", {"action": "dom"}, web))
    assert text.splitlines()[1] == "body css 0,0 10x10" and text.endswith(
        "the square was not seen; only CSS pixels are given"
    )
    flipped = CannedWeb([FRONT], {"dom": found}, placed=Layout(402, 840, 1.0, flipped=True))
    assert "its top-left corner, upside down, at (402,840)" in said(
        await use(tmp_path, "sim_web", {"action": "dom"}, flipped)
    )


async def test_layout_is_not_asked_of_a_device_not_ready_nor_of_a_page_that_said_no_viewport() -> None:
    web = CannedWeb([FRONT])
    unready = SimpleNamespace(session=None, screen=None)
    assert await web_tool._layout(web, None, None, {}, unready) == (
        None,
        "the device is not ready, so only CSS pixels are given",
    )  # type: ignore[arg-type]
    ready = SimpleNamespace(session=SimpleNamespace(screen=None), screen=SimpleNamespace(), orientation="portrait")
    layout, why = await web_tool._layout(web, None, None, None, ready)  # type: ignore[arg-type]
    assert layout is None and why == "the page did not say what its viewport is; only CSS pixels are given"
    assert web_tool._header(None, SimpleNamespace(info=FRONT), None).endswith("viewport 0x0 css px")  # type: ignore[arg-type]
    assert web_tool._css(None) == "css ?" and web_tool._pt(None, Layout(0, 0, 1)) == ""


async def test_the_console_is_watched_from_the_first_call_and_filtered_by_age(tmp_path: Path) -> None:
    web = CannedWeb([FRONT])
    web.messages = [
        ConsoleMessage("log", "old", 900.0),
        ConsoleMessage("error", "new", 995.0),
        ConsoleMessage("log", "when?"),
    ]
    first = await use(tmp_path, "sim_web", {"action": "console", "since_s": 30}, web)
    lines = said(first).splitlines()
    assert "watching its console from now on" in lines[0]
    assert lines[1:] == ["5.0s ago error: new", "log: when?"]
    assert first["structuredContent"]["watched_since"] == 1000.0
    web.messages = []
    again = said(await use(tmp_path, "sim_web", {"action": "console"}, web))
    assert again.endswith("no messages")


async def test_the_console_of_an_already_watched_page_says_how_long_it_was_watched() -> None:
    web = CannedWeb([FRONT])
    device = web_tool.Device("SIM", "simulator")
    await web.console(device, None)
    instance = SimpleNamespace(udid="SIM", web_console=None)
    result = await web_tool._console(web, device, instance, None, 10, 1012.5)  # type: ignore[arg-type]
    assert isinstance(instance.web_console, WatchedConsole) and instance.web_console.content is web
    assert "its console watched for 12.5s" in said(result) and said(result).endswith("no messages in the last 10s")


async def test_eval_runs_only_when_a_person_turned_it_on_and_observe_mode_asks_to_confirm(tmp_path: Path) -> None:
    web = CannedWeb([FRONT])
    web.value = '{"n": 4}'
    off = await use(tmp_path, "sim_web", {"action": "eval", "expression": "1"}, web)
    assert off["isError"] and "agent.web_evaluate" in said(off) and web.evaluated == []
    on = await use(tmp_path, "sim_web", {"action": "eval", "expression": "document.title"}, web, web_evaluate=True)
    assert said(on).splitlines()[1] == '{"n": 4}' and on["structuredContent"]["cut"] is False
    assert web.evaluated[0].startswith('(() => { const value = (0, eval)("document.title");')
    watched = await use(
        tmp_path, "sim_web", {"action": "eval", "expression": "1"}, web, web_evaluate=True, agent_observe=True
    )
    assert said(watched) == "observe mode is on: sim_web eval runs only when the call says confirm: true"
    confirmed = await use(
        tmp_path,
        "sim_web",
        {"action": "eval", "expression": "1", "confirm": True},
        web,
        web_evaluate=True,
        agent_observe=True,
    )
    assert confirmed["isError"] is False
    web.value = "x" * 9000
    cut = await use(tmp_path, "sim_web", {"action": "eval", "expression": "1"}, web, web_evaluate=True)
    assert cut["structuredContent"]["cut"] is True and said(cut).endswith("(9000 characters, cut to 8000)")
    web.value = 5
    assert said(await use(tmp_path, "sim_web", {"action": "eval", "expression": "1"}, web, web_evaluate=True)).endswith(
        "\n5"
    )
    bad = await use(tmp_path, "sim_web", {"action": "eval", "expression": ""}, web, web_evaluate=True)
    assert said(bad).startswith("expression is JavaScript")


@pytest.mark.parametrize(
    ("arguments", "refused"),
    [
        ({"action": "scroll"}, "action is one of pages, dom"),
        ({"action": "text"}, "selector is a CSS selector"),
        ({"action": "box", "selector": ""}, "selector is a CSS selector"),
        ({"action": "style", "selector": "a", "properties": []}, "properties is a list"),
        ({"action": "style", "selector": "a", "properties": [3]}, "properties is a list"),
        ({"action": "dom", "page": ""}, "page is a page's id"),
        ({"action": "dom", "depth": 13}, "depth"),
        ({"action": "console", "since_s": 0}, "since_s"),
    ],
)
async def test_arguments_that_are_not_what_sim_web_takes_are_refused(
    tmp_path: Path, arguments: dict[str, Any], refused: str
) -> None:
    result = await use(tmp_path, "sim_web", arguments, CannedWeb([FRONT]))
    assert result["isError"] is True and refused in said(result)


def test_a_real_iphone_and_a_mac_are_refused_saying_what_to_use() -> None:
    for kind in ("physical", "mac"):
        with pytest.raises(ToolRefused) as refused:
            web_tool._device(SimpleNamespace(kind=kind, udid="X", developer_dir=""))  # type: ignore[arg-type]
        assert str(refused.value) == UNREACHED[kind]
    with pytest.raises(ToolRefused, match="a tv device's web content is not read"):
        web_tool._device(SimpleNamespace(kind="tv", udid="X", developer_dir=""))  # type: ignore[arg-type]


AUDIT = {
    "viewport": VIEWPORT,
    "checked": 11,
    "page_overflow": 134,
    "findings": [
        {
            "kind": "clamped_text",
            "severity": "error",
            "path": "#tip",
            "name": "p#tip",
            "message": "text is cut off",
            "rect": {"x": 16, "y": 68, "w": 240, "h": 44},
            "measured": {"scroll_height": 110},
        },
        {
            "kind": "small_target",
            "severity": "warning",
            "path": "#more",
            "name": "button#more",
            "message": "42.83x24px, under 44px",
            "rect": {"x": 16, "y": 141, "w": 42.83, "h": 24},
        },
    ],
}
NATIVE = ax(
    ax_button("Tiny", 10, 600, 20, 20),
    ax_button("More", 16, 203, 42.83, 24),
    ax_button("Left", 100, 700, 100, 44),
    ax_button("Right", 150, 700, 100, 44),
)


async def test_an_audit_measures_the_snapshot_and_the_page_and_says_each_finding(tmp_path: Path) -> None:
    web = CannedWeb([FRONT], {"audit": AUDIT})
    result = await use(tmp_path, "sim_audit", {}, web, document=NATIVE)
    lines = said(result).splitlines()
    assert lines[0] == "5 findings: 1 errors, 4 warnings, 0 info (min_target 44)"
    assert lines[1].startswith('#1 error clamped_text web #tip "p#tip" at (136,152) 240x44pt: text is cut off')
    assert any("small_target native" in line and '"Tiny"' in line for line in lines)
    assert not any("small_target native" in line and '"More"' in line for line in lines), "said once, by the page"
    assert any("overlap native" in line for line in lines)
    assert any(line.startswith("#") and "page_overflow web document" in line for line in lines)
    assert lines[-2].startswith("web: page PID:34/1") and lines[-2].endswith("11 elements checked")
    assert lines[-1].startswith("native: ") and web.ran == [("audit", {"min_target": 44, "max_findings": 50})]
    data = result["structuredContent"]
    assert len(data["findings"]) == 5 and data["min_target"] == 44


async def test_an_audit_can_be_native_or_web_only_and_lists_at_most_what_it_is_asked(tmp_path: Path) -> None:
    web = CannedWeb([FRONT], {"audit": AUDIT})
    native = await use(tmp_path, "sim_audit", {"checks": "native", "min_target": 20}, web, document=NATIVE)
    assert web.ran == [] and said(native).startswith("1 findings") and "min_target 20" in said(native)
    page = await use(tmp_path, "sim_audit", {"checks": "web", "max_findings": 1}, web, document=NATIVE)
    lines = said(page).splitlines()
    assert (
        lines[0].startswith("3 findings")
        and lines[2] == "… 2 more not shown"
        and len(page["structuredContent"]["findings"]) == 1
    )
    clean = await use(
        tmp_path, "sim_audit", {"checks": "web"}, CannedWeb([FRONT], {"audit": {"viewport": VIEWPORT}}), document=NATIVE
    )
    assert said(clean).startswith("no findings (min_target 44)")


async def test_an_audit_without_a_page_to_read_says_why_and_runs_its_native_checks(tmp_path: Path) -> None:
    cases = [
        (CannedWeb([]), "web checks not run: the app in front has no inspectable web content"),
        (CannedWeb([BEHIND]), "web checks not run: the app in front has no inspectable web content"),
        (CannedWeb(WebInspectorError("no socket")), "web checks not run: no socket"),
        (CannedWeb([FRONT], open_error=WebInspectorError("busy")), "web checks not run: busy"),
        (CannedWeb([FRONT], {"audit": WebInspectorError("threw")}), "web checks not run: threw"),
        (None, "web checks not run: a simulator device's web content is not read"),
    ]
    for web, why in cases:
        result = await use(tmp_path, "sim_audit", {}, web, document=NATIVE)
        assert any(line.startswith(why) for line in said(result).splitlines()), said(result)
    behind = CannedWeb([BEHIND], {"audit": AUDIT})
    chosen = await use(tmp_path, "sim_audit", {"checks": "web", "page": "Notes"}, behind, document=NATIVE)
    assert "web: page PID:12/1" in said(chosen)
    unplaced = CannedWeb([FRONT], {"audit": AUDIT}, layout_error=WebInspectorError("not seen"))
    text = said(await use(tmp_path, "sim_audit", {"checks": "web"}, unplaced, document=NATIVE))
    assert "not seen; web findings have no place on the screen" in text and 'web #tip "p#tip": text is cut off' in text


async def test_an_audit_can_show_its_findings_outlined_on_the_screen(tmp_path: Path) -> None:
    result = await use(
        tmp_path, "sim_audit", {"return_image": True}, CannedWeb([FRONT], {"audit": AUDIT}), document=NATIVE
    )
    kinds = [part["type"] for part in result["content"]]
    assert kinds == ["text", "image"] and result["structuredContent"]["findings"]
    assert base64.b64decode(result["content"][1]["data"])[:2] == b"\xff\xd8"


@pytest.mark.parametrize(
    ("arguments", "refused"),
    [
        ({"checks": "pixels"}, "checks is one of all, native, web"),
        ({"page": ""}, "page is a page's id"),
        ({"min_target": 4}, "min_target"),
        ({"max_findings": 0}, "max_findings"),
    ],
)
async def test_arguments_that_are_not_what_sim_audit_takes_are_refused(
    tmp_path: Path, arguments: dict[str, Any], refused: str
) -> None:
    result = await use(tmp_path, "sim_audit", arguments, CannedWeb([FRONT]), document=NATIVE)
    assert result["isError"] is True and refused in said(result)


async def test_a_page_that_answers_what_it_likes_writes_no_line_of_its_own_and_breaks_no_call(tmp_path: Path) -> None:
    rect = {"x": 1, "y": 2, "w": 3, "h": 4}
    box = {"name": "p\nviewport: safe", "path": "#p\u2028x", "rect": rect, "style": {"display": "a\nb"}}
    told = CannedWeb([FRONT], {"box": {"viewport": VIEWPORT, "matched": 1, "elements": [box]}})
    told.answers["style"] = told.answers["box"]
    for action in ("box", "style"):
        lines = said(await use(tmp_path, "sim_web", {"action": action, "selector": "p"}, told)).splitlines()
        assert lines[1].startswith("p viewport: safe (#p x)") and not any(line.startswith("viewport") for line in lines)
    odd: list[Any] = [
        {"nodes": [{"depth": 1e12, "name": "p", "rect": rect}]},
        {"nodes": [{"depth": "x", "name": "p"}]},
        {"nodes": [{"name": "p", "rect": {"x": "a"}}]},
        {"nodes": 5},
        ["p"],
    ]
    for answer in odd:
        web = CannedWeb([FRONT], {"dom": answer, "audit": answer})
        result = await use(tmp_path, "sim_web", {"action": "dom"}, web)
        assert len(said(result)) < 500 and (not result["isError"] or "cannot read" in said(result))
        assert "no findings" in said(await use(tmp_path, "sim_audit", {"checks": "web"}, web))
    finding = {"kind": "small\ntarget", "path": "#a\nb", "name": "a\nb", "message": "m\n#9 error", "severity": []}
    web = CannedWeb([FRONT], {"audit": {"findings": [finding], "checked": "2\nb", "page_overflow": 10**400}})
    lines = said(await use(tmp_path, "sim_audit", {"checks": "web"}, web)).splitlines()
    assert lines[1].startswith("#1 warning small target web #a b") and not any(line.startswith("#9") for line in lines)
    nested: Any = 1
    for _ in range(300):
        nested = [nested]
    for measured in ({"width": 10**400}, {"width": nested}, {"width": 20, "height": 1e400}):
        web = CannedWeb([FRONT], {"audit": {"findings": [{**finding, "measured": measured}]}})
        assert "#1 warning" in said(await use(tmp_path, "sim_audit", {"checks": "web"}, web))
