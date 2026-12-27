# SPDX-License-Identifier: Apache-2.0
"""A screen's tree as things a step can name (`core.find`): every element with its kind, its whole name, how it stands,
what it is in and what is in front of it.

More than a snapshot lists: a snapshot leaves out what only holds the rest and what is past ``max_elements``, and a name
that stands twice on the screen must be found twice, also when the second was not listed.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from sim_mirror.connectors.base import Screen
from sim_mirror.flows.driver import Box, FlowThing
from sim_mirror.perception.model import ElementNode, Frame, ScreenTree
from sim_mirror.perception.occlusion import covers
from sim_mirror.perception.orientation import Interface
from sim_mirror.perception.snapshot import CONTAINERS, LineParts, line_parts, visible_middle

#: What a line calls an element, in a walkthrough's words where the two differ.
_KINDS = {
    "picker": "combobox", "popupbutton": "combobox", "radiobutton": "radio", "outlinerow": "treeitem",
    "disclosuretriangle": "button", "icon": "button", "grid": "table",
}  # fmt: skip
#: What only holds other things, by its role. A role that is not here is a ``group``.
_HOLDERS = {
    "Table": "list", "CollectionView": "list", "Toolbar": "toolbar", "NavigationBar": "navigation",
    "TabBar": "navigation", "Navigation": "navigation", "Grid": "table", "Row": "row", "Cell": "cell",
    "ListItem": "listitem",
}  # fmt: skip
#: Windows in front of the rest, by the role each reader gives them.
_WINDOWS = {"Alert": "alert", "Sheet": "dialog", "Dialog": "dialog", "Popover": "dialog", "FullScreen": "dialog"}
#: Kinds that are on or off, and how a reader writes each.
_SWITCHED = frozenset({"switch", "checkbox", "radio", "menuitemcheckbox", "menuitemradio"})
_ON, _OFF = frozenset({"1", "on", "true", "checked"}), frozenset({"0", "off", "false", "unchecked"})
#: Kinds of which one is chosen: one that does not say it is, is not.
_CHOSEN = frozenset({"tab", "radio"})


@dataclass(frozen=True)
class Spot:
    """Where a touch on a thing lands, in the interface's points: its driver's ``key``."""

    x: float
    y: float
    #: Whether it only holds other things, so that a touch there means whatever it holds and not it.
    holds: bool = False


def _box(frame: Frame | None) -> Box | None:
    return None if frame is None else (frame.x, frame.y, frame.width, frame.height)


def _walk(tree: ScreenTree) -> Iterator[tuple[ElementNode, int | None]]:
    """Each element with the place of the one it is in, in the order they are read."""
    place = 0

    def down(node: ElementNode, inside: int | None) -> Iterator[tuple[ElementNode, int | None]]:
        nonlocal place
        mine, place = place, place + 1
        yield node, inside
        for child in node.children:
            yield from down(child, mine)

    for root in tree.roots:
        yield from down(root, None)


def _on(node: ElementNode, kind: str) -> bool | None:
    said = node.value.strip().casefold()
    if kind in _SWITCHED and said in _ON | _OFF:
        return said in _ON
    if "Selected" in node.traits:
        return True
    return False if kind in _CHOSEN else None


def _thing(
    node: ElementNode, inside: int | None, parts: LineParts | None, covered: str | None, screen: Screen
) -> FlowThing:
    spot = None if parts is None else Spot(*parts.middle)
    if parts is None and (middle := visible_middle(node.frame, screen)) is not None:
        spot = Spot(*middle, holds=True)
    if node.role in _WINDOWS:
        kind = _WINDOWS[node.role]
    elif parts is not None:
        kind = _KINDS.get(parts.kind, parts.kind)
    else:
        # A row a list keeps below the edge of the screen is no row one can count or look in.
        kind = _HOLDERS.get(node.role, "group") if spot is not None else "group"
    # What is off the screen, or says nothing, has no name to be found by: it only says what is in what.
    name = (node.label or node.title) if parts is not None or node.role in CONTAINERS or node.role in _WINDOWS else ""
    value = node.value if parts is not None and node.value.strip() and node.value != name else None
    return FlowThing(
        kind=kind,
        name=name,
        value=value,
        id=node.identifier if spot is not None else "",
        box=_box(node.frame),
        on=_on(node, kind),
        held=node.disabled,
        covered=covered,
        inside=inside,
        key=spot,
    )


def things(tree: ScreenTree, screen: Screen) -> list[FlowThing]:
    """Everything on the screen, `screen` being the device's own. What is behind a window that stands open counts as
    covered by it. Each thing's ``key`` is its `Spot`, None for what is off the screen."""
    interface = Interface(tree.screen or screen, tree.orientation)
    found = covers(tree, interface.screen)
    walked = list(_walk(tree))
    inside = [place for _node, place in walked]

    def within(index: int, holder: int) -> bool:
        at: int | None = index
        while at is not None and at != holder:
            at = inside[at]
        return at == holder

    windows = [(index, node) for index, (node, _place) in enumerate(walked) if node.role in _WINDOWS]
    listed: list[FlowThing] = []
    for index, (node, place) in enumerate(walked):
        parts = line_parts(node, interface.screen, found)
        covered = parts.covered if parts is not None else None
        for at, window in windows:
            # Later stands in front. One that is not said to stop the rest covers only what is under it.
            behind = index < at and not within(at, index)
            if covered is None and parts is not None and behind and (tree.modal is not None or _under(parts, window)):
                covered = f"{_WINDOWS[window.role]} “{window.label}”" if window.label else _WINDOWS[window.role]
        listed.append(_thing(node, place, parts, covered, interface.screen))
    return listed


def _under(parts: LineParts, window: ElementNode) -> bool:
    frame, (x, y) = window.frame, parts.middle
    return frame is not None and frame.x <= x <= frame.x + frame.width and frame.y <= y <= frame.y + frame.height
