# SPDX-License-Identifier: Apache-2.0
"""A snapshot of a web view whose accessibility says nothing, read from its page instead of its pixels.

WebKit builds a web view's accessibility tree only when something asks for it the way VoiceOver does, so a
hybrid app's screen can read as nothing at all to accessibility while its page is all there. When a device's
accessibility says nothing, its snapshot reads the page of the app in front through its inspector (`content`) -- its
controls, and the text on screen -- with each element placed where the page is on the screen, so a ref taps it; the
pixels then add only what the page did not say, such as the status bar (`perception.readers.compose`).

An app may show several web views: each page that says it is shown is read, and placed where its own web view is; what
lies under a smaller one is said to be covered by it. A page that cannot be read leaves the snapshot to the pixels, with
why; an app with no inspectable page says how a test build is opened to inspection (`content.TEST_BUILD`).
"""

from __future__ import annotations

from collections.abc import Awaitable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from sim_mirror.connectors.base import Screen, ScreenSource
from sim_mirror.perception.model import WEB, ElementNode, Frame, ScreenTree
from sim_mirror.perception.orientation import PORTRAIT, Interface, Orientation
from sim_mirror.web import scripts
from sim_mirror.web.content import TEST_BUILD, Device, WebContent
from sim_mirror.web.geometry import Layout, Viewport
from sim_mirror.web.page import PageInfo, WebInspectorError, listed, mapping

#: The most elements a snapshot reads from a page.
ELEMENTS_MAX = 150
#: The most web views of the app in front that are read.
PAGES_MAX = 4
#: What covers an element that lies under another web view.
OTHER_VIEW = "another web view"
#: Said when accessibility says nothing and the app in front has no page to inspect.
NO_PAGE = f"if this screen is a web page, its own elements cannot be read. {TEST_BUILD}"


def web_lines(count: int, app: str) -> str:
    """Said when a snapshot's lines were read from a page."""
    lines = "line was" if count == 1 else "lines were"
    return (
        f"{count} {lines} read from the web content of {app} through its inspector, as accessibility said nothing: a "
        "ref taps its middle; sim_web reads more of the page"
    )


class WebContentReader:
    """The page of the app in front, as a tree in the interface's points."""

    def __init__(self, content: WebContent, device: Device, source: ScreenSource, screen: Screen) -> None:
        self._content = content
        self._device = device
        self._source = source
        self._screen = screen

    async def read(self) -> ScreenTree:
        return await self._read(PORTRAIT)

    async def read_in(self, orientation: Awaitable[Orientation]) -> ScreenTree:
        return await self._read(await orientation)

    async def _read(self, orientation: Orientation) -> ScreenTree:
        interface = Interface(self._screen, orientation)
        try:
            pages = await self._content.pages(self._device)
        except WebInspectorError:
            return ScreenTree(orientation=orientation)
        front = [page for page in pages if page.active][:PAGES_MAX]
        if not front:
            return ScreenTree(notes=(NO_PAGE,), orientation=orientation)
        read: list[_Read] = []
        missed: list[str] = []
        # One after another: each draws on the screen to find itself.
        for info in front:
            beside = tuple(page.id for page in front if page is not info)
            try:
                found = await self._page(info, beside, interface)
            except WebInspectorError as exc:
                missed.append(str(exc))
            else:
                read.extend(found)
        nodes = tuple(_behind(node, one, read) for one in read for node in one.nodes)
        count = sum(1 for node in nodes for each in node.walk() if each.label or each.value)
        notes = [web_lines(count, front[0].app)] if count else []
        if missed and not count:
            notes.append(f"the web content in front could not be read: {missed[0]}")
        elif missed:
            more = "1 more page" if len(missed) == 1 else f"{len(missed)} more pages"
            notes.append(f"{more} of {front[0].app} could not be read: {missed[0]}")
        return ScreenTree(nodes, notes=tuple(notes), orientation=orientation)

    async def _page(self, info: PageInfo, beside: tuple[str, ...], interface: Interface) -> list[_Read]:
        """One page's elements and where its web view is; nothing for a page that says it is not shown."""
        page = await self._content.open(self._device, info.id)
        try:
            found = await self._content.run(page, scripts.ELEMENTS, {"max_nodes": ELEMENTS_MAX})
            raw = found.get("viewport") if isinstance(found, dict) else None
            viewport = Viewport.of(raw)
            if mapping(raw).get("shown") is False:
                return []
            layout = await self._content.layout(self._device, page, viewport, self._source, interface, beside=beside)
        finally:
            await page.close()
        placed = layout.rect({"x": 0, "y": 0, "w": viewport.width, "h": viewport.height})
        assert placed is not None, "a viewport has numbers"
        return [_Read(Frame(*placed), _tree(listed(found.get("elements")), layout))]


@dataclass(frozen=True)
class _Read:
    """A page as it was read: where its web view is, and what is in it."""

    frame: Frame
    nodes: tuple[ElementNode, ...]


def _behind(node: ElementNode, mine: _Read, read: Sequence[_Read]) -> ElementNode:
    """An element, with what lies under a smaller web view of the same screen said to be covered by it: a page knows
    nothing of the web views beside its own, and one that lies wholly under a larger one is not found on the screen."""
    children = tuple(_behind(child, mine, read) for child in node.children)
    covered = node.covered
    if node.frame is not None and not covered:
        x, y = node.frame.x + node.frame.width / 2, node.frame.y + node.frame.height / 2
        for other in read:
            box = other.frame
            smaller = box.width * box.height < mine.frame.width * mine.frame.height
            if smaller and box.x <= x <= box.x + box.width and box.y <= y <= box.y + box.height:
                covered = OTHER_VIEW
    return replace(node, children=children, covered=covered)


def _tree(raw: Sequence[Any], layout: Layout) -> tuple[ElementNode, ...]:
    """A page's elements, each in what the page says it is in -- or in the nearest of those that has a place."""
    nodes = [_node(one, layout) for one in raw]
    children: dict[int, list[ElementNode]] = {}
    # From the last: what holds an element always stands before it.
    for index in range(len(nodes) - 1, -1, -1):
        node, held = nodes[index], children.pop(index, [])
        said = raw[index].get("in") if isinstance(raw[index], dict) else None
        at = said if isinstance(said, int) and 0 <= said < index else -1
        mine = held if node is None else [replace(node, children=tuple(held))]
        children[at] = [*mine, *children.get(at, [])]
    return tuple(children.get(-1, []))


def _node(raw: Any, layout: Layout) -> ElementNode | None:
    if not isinstance(raw, dict):
        return None
    placed = layout.rect(raw.get("rect"))
    if placed is None:
        return None
    traits = (("selected", "Selected"), ("editing", "IsEditing"))
    return ElementNode(
        role=str(raw.get("kind") or "StaticText"),
        label=str(raw.get("label") or ""),
        identifier=str(raw.get("id") or ""),
        value=str(raw.get("value") or ""),
        frame=Frame(*placed),
        traits=tuple(trait for key, trait in traits if raw.get(key)),
        disabled=bool(raw.get("disabled")),
        source=WEB,
        covered=str(raw.get("covered") or ""),
    )
