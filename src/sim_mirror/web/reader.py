# SPDX-License-Identifier: Apache-2.0
"""A snapshot of a web view whose accessibility says nothing, read from its page instead of its pixels.

WebKit builds a web view's accessibility tree only when something asks for it the way VoiceOver does, so a
hybrid app's screen can read as nothing at all to accessibility while its page is all there. When a device's
accessibility says nothing, its snapshot reads the page of the app in front through its inspector (`content`) -- its
controls, and the text on screen -- with each element placed where the page is on the screen, so a ref taps it; the
pixels then add only what the page did not say, such as the status bar (`perception.readers.compose`).

A page that cannot be read leaves the snapshot to the pixels, with why; a device with no inspectable page says nothing
here at all.
"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from sim_mirror.connectors.base import Screen, ScreenSource
from sim_mirror.perception.model import WEB, ElementNode, Frame, ScreenTree
from sim_mirror.perception.orientation import PORTRAIT, Interface, Orientation
from sim_mirror.web import scripts
from sim_mirror.web.content import Device, WebContent
from sim_mirror.web.geometry import Viewport
from sim_mirror.web.page import WebInspectorError

#: The most elements a snapshot reads from a page.
ELEMENTS_MAX = 150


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
        front = [page for page in pages if page.active]
        if not front:
            return ScreenTree(orientation=orientation)
        try:
            page = await self._content.open(self._device, front[0].id)
        except WebInspectorError as exc:
            return ScreenTree(notes=(f"the web content in front could not be read: {exc}",), orientation=orientation)
        try:
            found = await self._content.run(page, scripts.ELEMENTS, {"max_nodes": ELEMENTS_MAX})
            viewport = Viewport.of(found.get("viewport") if isinstance(found, dict) else None)
            layout = await self._content.layout(self._device, page, viewport, self._source, interface)
        except WebInspectorError as exc:
            return ScreenTree(notes=(f"the web content in front could not be read: {exc}",), orientation=orientation)
        finally:
            await page.close()
        nodes = tuple(node for raw in found.get("elements") or [] if (node := _node(raw, layout)) is not None)
        notes = (web_lines(len(nodes), front[0].app),) if nodes else ()
        return ScreenTree(nodes, notes=notes, orientation=orientation)


def _node(raw: Any, layout: Any) -> ElementNode | None:
    if not isinstance(raw, dict):
        return None
    placed = layout.rect(raw.get("rect"))
    if placed is None:
        return None
    return ElementNode(
        role=str(raw.get("kind") or "StaticText"),
        label=str(raw.get("label") or ""),
        identifier=str(raw.get("id") or ""),
        value=str(raw.get("value") or ""),
        frame=Frame(*placed),
        disabled=bool(raw.get("disabled")),
        source=WEB,
    )
