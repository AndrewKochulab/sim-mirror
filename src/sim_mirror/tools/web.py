# SPDX-License-Identifier: Apache-2.0
"""`sim_web`: read the web content of an app's web view through its engine's inspector (`sim_mirror.web`).

``pages`` lists what can be inspected; ``dom``, ``style``, ``text`` and ``box`` read a page with SimMirror's own
scripts, which change nothing, and say where each element is on the screen in the interface's points -- so `sim_act`
taps it by point -- as well as in the page's CSS pixels; ``console`` gives what the page logged, watched from the first
call; and ``eval`` runs an agent's own script, only while ``agent.web_evaluate`` is on, and under observe mode only when
the call confirms. Every answer also carries what it read as ``structuredContent``.
"""

from __future__ import annotations

import json
from typing import Any

from sim_mirror.connectors.base import Capability
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.perception.orientation import Interface
from sim_mirror.tools.context import ToolContext, flag_arg, make_tool, ready_device, whole_arg
from sim_mirror.tools.results import Result, ToolRefused, text
from sim_mirror.tools.schemas import (
    WEB_ACTIONS,
    WEB_DEPTH,
    WEB_EXPRESSION_MAX,
    WEB_NODES,
    WEB_PROPERTIES_MAX,
    WEB_SELECTOR_MAX,
    WEB_SINCE_S,
)
from sim_mirror.web import scripts
from sim_mirror.web.console import watched as console_watched
from sim_mirror.web.content import NOT_INSPECTABLE, UNREACHED, WEB_KINDS, Device, WebContent
from sim_mirror.web.geometry import Layout, Viewport
from sim_mirror.web.page import WebInspectorError, WebPage, mapping, one_line, reading

ACTIONS = WEB_ACTIONS
SELECTOR_MAX = WEB_SELECTOR_MAX
PROPERTIES_MAX = WEB_PROPERTIES_MAX
PROPERTY_MAX = 64
EXPRESSION_MAX = WEB_EXPRESSION_MAX
#: The longest answer an agent's script may give, in characters.
EVAL_ANSWER_MAX = 8000
DEPTH = WEB_DEPTH
NODES = WEB_NODES
SINCE_S = WEB_SINCE_S
#: The most characters of an element's text whose glyphs are measured.
GLYPHS_MAX = 4000
#: The longest line said of an element, in characters: the text measured, and what is said of it.
LINE_MAX = GLYPHS_MAX + 1000
#: What ``style`` reads when no properties are named: what decides whether text and boxes show.
STYLE_DEFAULT = (
    "display", "position", "width", "height", "overflow-x", "overflow-y", "text-overflow", "white-space",
    "-webkit-line-clamp", "-webkit-box-orient", "line-height", "font-size", "font-family", "padding", "margin",
    "visibility", "opacity", "z-index", "transform",
)  # fmt: skip
_EVAL = (
    "(() => {{ const value = (0, eval)({source}); "
    "return JSON.stringify(value === undefined ? null : value, (k, v) => typeof v === 'bigint' ? String(v) : v); }})()"
)


def _n(value: float) -> str:
    """A number in two decimals at most, as short as it reads."""
    return f"{round(value, 2):g}"


def _css(rect: Any) -> str:
    if not isinstance(rect, dict):
        return "css ?"
    return f"css {_n(rect.get('x', 0))},{_n(rect.get('y', 0))} {_n(rect.get('w', 0))}x{_n(rect.get('h', 0))}"


def _pt(rect: Any, layout: Layout | None) -> str:
    placed = layout.rect(rect) if layout is not None else None
    if placed is None:
        return ""
    x, y, w, h = placed
    return f" · pt {_n(x)},{_n(y)} {_n(w)}x{_n(h)} · tap ({round(x + w / 2)},{round(y + h / 2)})"


def _selector(args: dict[str, Any], *, required: bool) -> str | None:
    value = args.get("selector")
    if value is None and not required:
        return None
    if not isinstance(value, str) or not 0 < len(value) <= SELECTOR_MAX:
        raise ToolRefused(f"selector is a CSS selector of at most {SELECTOR_MAX} characters, such as #tip or .card p")
    return value


def _properties(value: object) -> list[str]:
    if value is None:
        return list(STYLE_DEFAULT)
    if not (
        isinstance(value, list)
        and 0 < len(value) <= PROPERTIES_MAX
        and all(isinstance(p, str) and 0 < len(p) <= PROPERTY_MAX for p in value)
    ):
        raise ToolRefused(f"properties is a list of at most {PROPERTIES_MAX} CSS property names")
    return value


def _page_arg(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not 0 < len(value) <= 200:
        raise ToolRefused("page is a page's id from sim_web pages, or its app's name, bundle id or pid")
    return value


def _device(instance: DeviceInstance) -> Device:
    if instance.kind not in WEB_KINDS:
        raise ToolRefused(
            UNREACHED.get(instance.kind, f"a {instance.kind} device's web content is not read"), "unsupported"
        )
    return Device(instance.udid, instance.kind, instance.developer_dir)


def _content(ctx: ToolContext) -> WebContent:
    web = ctx.actions.web
    if web is None:
        raise ToolRefused("this SimMirror reads no web content", "unsupported")
    return web


async def _layout(
    web: WebContent, device: Device, page: WebPage, found: Any, instance: DeviceInstance
) -> tuple[Layout | None, str | None]:
    """Where the page is on the screen, or why that could not be found."""
    session, screen = instance.session, instance.screen
    if session is None or screen is None:
        return None, "the device is not ready, so only CSS pixels are given"
    try:
        viewport = Viewport.of(found.get("viewport") if isinstance(found, dict) else None)
        return await web.layout(device, page, viewport, session.screen, Interface(screen, instance.orientation)), None
    except WebInspectorError as exc:
        return None, f"{exc}; only CSS pixels are given"


def _header(found: Any, page: WebPage, layout: Layout | None) -> str:
    viewport = found.get("viewport") if isinstance(found, dict) else {}
    viewport = viewport if isinstance(viewport, dict) else {}
    place = ""
    if layout is not None:
        corner = "its top-left corner, upside down," if layout.flipped else "viewport"
        place = f" · 1 css px = {_n(layout.scale)}pt, {corner} at ({_n(layout.x)},{_n(layout.y)})"
    size = f"viewport {_n(viewport.get('iw', 0))}x{_n(viewport.get('ih', 0))} css px"
    zoom = viewport.get("vs", 1)
    zoomed = f" zoomed {_n(zoom)}x" if isinstance(zoom, int | float) and zoom != 1 else ""
    return f"{page.info.line()} · {size}{zoomed}{place}"


def _dom_lines(found: dict[str, Any], layout: Layout | None) -> list[str]:
    lines: list[str] = []
    for node in found.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        said = node.get("label") or node.get("text") or ""
        parts = [
            "  " * min(int(node.get("depth") or 0), DEPTH[1]) + str(node.get("name")),
            f'"{said}"' if said else "",
            _css(node.get("rect")) + _pt(node.get("rect"), layout),
            "control" if node.get("control") else "",
            "hidden" if not node.get("visible", True) else "",
            str(node.get("position")) if node.get("position") in ("fixed", "sticky", "absolute") else "",
        ]
        clipped = node.get("clipped")
        if isinstance(clipped, dict):
            scroll, client = clipped.get("scroll") or [0, 0], clipped.get("client") or [0, 0]
            parts.append(f"clipped: scroll {scroll[0]}x{scroll[1]} > client {client[0]}x{client[1]}")
        if node.get("folded"):
            parts.append(f"(+{node['folded']} children)")
        lines.append(" ".join(part for part in parts if part))
    if found.get("more"):
        lines.append(f"… {found['more']} more elements not shown: raise max_nodes, or narrow selector")
    return lines


def _text_lines(found: dict[str, Any], layout: Layout | None) -> list[str]:
    style = found.get("style") or {}
    scroll, client = found.get("scroll") or [0, 0], found.get("client") or [0, 0]
    lines = [
        f"{found.get('name')} ({found.get('path')}): display {style.get('display')}, overflow {style.get('overflow')}, "
        f"text-overflow {style.get('textOverflow')}, white-space {style.get('whiteSpace')}, line-clamp "
        f"{style.get('lineClamp') or 'none'}, line-height {style.get('lineHeight')}",
        f"box {_css(found.get('rect'))}{_pt(found.get('rect'), layout)}",
        f"visible part {_css(found.get('clip'))}{_pt(found.get('clip'), layout)}",
    ]
    overflow = []
    if scroll[1] > client[1]:
        overflow.append(f"{scroll[1] - client[1]}px of content below the box")
    if scroll[0] > client[0]:
        overflow.append(f"{scroll[0] - client[0]}px across")
    lines.append(
        f"scroll {scroll[0]}x{scroll[1]}, client {client[0]}x{client[1]}"
        + (f": {', '.join(overflow)} hidden" if overflow else ": all of it fits")
    )
    hidden, glyphs = int(found.get("hidden") or 0), int(found.get("glyphs") or 0)
    lines.append(f"{glyphs} glyphs, {hidden} outside the visible part" + (" (text cut short)" if hidden else ""))
    for number, line in enumerate(found.get("lines") or [], 1):
        mark = " -- hidden" if line.get("hidden") else ""
        lines.append(
            f'  line {number} "{line.get("text")}" {_css(line.get("rect"))}{_pt(line.get("rect"), layout)}{mark}'
        )
    last = found.get("last")
    if isinstance(last, dict):
        mark = "visible" if last.get("visible") else "hidden"
        lines.append(
            f'last glyph "{last.get("char")}" {_css(last.get("rect"))}{_pt(last.get("rect"), layout)} -- {mark}'
        )
    if found.get("truncated"):
        lines.append(f"only the first {GLYPHS_MAX} characters were measured")
    lines.append(f'text: "{found.get("text")}"')
    return lines


def _elements_lines(found: dict[str, Any], layout: Layout | None, kind: str) -> list[str]:
    lines = []
    for element in found.get("elements") or []:
        lines.append(
            f"{element.get('name')} ({element.get('path')}) "
            f"{_css(element.get('rect'))}{_pt(element.get('rect'), layout)}"
        )
        if kind == "style":
            for key, value in (element.get("style") or {}).items():
                lines.append(f"  {key}: {value or '(not set)'}")
        else:
            scroll, client = element.get("scroll") or [0, 0], element.get("client") or [0, 0]
            lines.append(
                f"  scroll {scroll[0]}x{scroll[1]}, client {client[0]}x{client[1]}, offset "
                f"{'x'.join(str(v) for v in element.get('offset') or [])}, scrolled to "
                f"{','.join(_n(v) for v in element.get('scrolled') or [])}, position {element.get('position')}, "
                f"overflow {element.get('overflow')}, margin {element.get('margin')}, "
                f"padding {element.get('padding')}, "
                f"border {element.get('border')}" + ("" if element.get("visible", True) else ", not shown")
            )
    return lines


def _lines(action: str, found: dict[str, Any], layout: Layout | None) -> list[str]:
    """What a script found, each thing on a line of its own, whatever the page put into its names and texts."""
    if action == "dom":
        lines = _dom_lines(found, layout)
    elif action == "text":
        lines = _text_lines(found, layout)
    else:
        lines = _elements_lines(found, layout, action)
        if found.get("matched", 0) > len(found.get("elements") or []):
            lines.append(f"… {found['matched'] - len(found['elements'])} more match")
    return [one_line(line, LINE_MAX) for line in lines]


async def _pages(web: WebContent, device: Device) -> Result:
    pages = await web.pages(device)
    if not pages:
        raise WebInspectorError(NOT_INSPECTABLE)
    data = {"pages": [page.__dict__ for page in pages]}
    return text("\n".join(page.line() for page in pages), data=data)


async def _console(
    web: WebContent, device: Device, instance: DeviceInstance, wanted: str | None, since_s: int | None, now: float
) -> Result:
    info, messages, started, fresh = await web.console(device, wanted)
    # The watch now kept is the console a timeline of this device reads.
    console_watched(web, instance)
    kept = [m for m in messages if since_s is None or m.at is None or m.at >= now - since_s]
    watched = (
        "watching its console from now on: messages logged before this call were not kept by the page's engine "
        "unless an inspector was attached"
        if fresh
        else f"its console watched for {_n(now - started)}s"
    )
    lines = [f"{info.line()} · {watched}", *(m.line(now) for m in kept)]
    if not kept:
        lines.append("no messages" + (f" in the last {since_s}s" if since_s else ""))
    data = {"page": info.id, "messages": [m.__dict__ for m in kept], "watched_since": started}
    return text("\n".join(lines), data=data)


async def _eval(page: WebPage, expression: str) -> Result:
    value = await page.evaluate(_EVAL.format(source=json.dumps(expression)))
    said = value if isinstance(value, str) else json.dumps(value)
    cut = len(said) > EVAL_ANSWER_MAX
    body = said[:EVAL_ANSWER_MAX] + (f"… ({len(said)} characters, cut to {EVAL_ANSWER_MAX})" if cut else "")
    return text(f"{page.info.line()}\n{body}", data={"page": page.info.id, "value": body, "cut": cut})


def _expression(args: dict[str, Any], ctx: ToolContext) -> str:
    if not ctx.config.web_evaluate:
        raise ToolRefused(
            "sim_web eval runs your own script in the page, which can change it, so it is off: a person turns it on "
            "with `sim-mirror config set agent.web_evaluate true`. dom, style, text, box and console read the page "
            "without it",
            "not_allowed",
        )
    if ctx.config.agent_observe and not flag_arg(args.get("confirm"), "confirm"):
        raise ToolRefused("observe mode is on: sim_web eval runs only when the call says confirm: true", "not_allowed")
    expression = args.get("expression")
    if not isinstance(expression, str) or not 0 < len(expression) <= EXPRESSION_MAX:
        raise ToolRefused(f"expression is JavaScript of at most {EXPRESSION_MAX} characters")
    return expression


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    action = args.get("action")
    if action not in ACTIONS:
        raise ToolRefused(f"action is one of {', '.join(ACTIONS)}")
    wanted = _page_arg(args.get("page"))
    expression = _expression(args, ctx) if action == "eval" else ""
    since = args.get("since_s")
    since_s = whole_arg(since, SINCE_S[1], SINCE_S, "since_s") if since is not None else None
    argument: dict[str, Any] = {}
    script = ""
    if action == "dom":
        argument = {
            "selector": _selector(args, required=False),
            "depth": whole_arg(args.get("depth"), 3, DEPTH, "depth"),
            "max_nodes": whole_arg(args.get("max_nodes"), 60, NODES, "max_nodes"),
            "hidden": flag_arg(args.get("hidden"), "hidden"),
        }
        script = scripts.DOM
    elif action == "style":
        argument = {
            "selector": _selector(args, required=True),
            "properties": _properties(args.get("properties")),
            "all": flag_arg(args.get("all"), "all"),
        }
        script = scripts.STYLE
    elif action == "text":
        argument = {"selector": _selector(args, required=True), "max_chars": GLYPHS_MAX}
        script = scripts.TEXT
    elif action == "box":
        argument = {"selector": _selector(args, required=True)}
        script = scripts.BOX
    instance = await ready_device(ctx)
    device = _device(instance)
    web = _content(ctx)
    try:
        if action == "pages":
            return await _pages(web, device)
        if action == "console":
            return await _console(web, device, instance, wanted, since_s, web.clock())
        page = await web.open(device, wanted)
        try:
            if action == "eval":
                return await _eval(page, expression)
            found = mapping(await web.run(page, script, argument))
            if found.get("matched") == 0:
                raise ToolRefused(f"nothing on the page matches {argument.get('selector')!r}", "not_found")
            layout, why = await _layout(web, device, page, found, instance)
        finally:
            await page.close()
        with reading():
            lines = [_header(found, page, layout), *_lines(action, found, layout)]
    except WebInspectorError as exc:
        raise ToolRefused(str(exc), "not_found" if str(exc) == NOT_INSPECTABLE else "failed") from None
    if why:
        lines.append(why)
    data = {"page": page.info.id, "found": found}
    if layout is not None:
        data["layout"] = {"x": layout.x, "y": layout.y, "scale": layout.scale, "flipped": layout.flipped}
    return text("\n".join(lines), data=data)


TOOL = make_tool("sim_web", (Capability.SCREENSHOT,), run)
