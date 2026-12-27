# SPDX-License-Identifier: Apache-2.0
"""Where a page is on the screen: its CSS pixels as the interface's points, which taps and snapshots use.

A page cannot say where its web view is: ``getBoundingClientRect`` is measured from its own viewport, and a web view may
sit anywhere, under a bar, inset by the safe area, zoomed. So SimMirror asks the page's inspector to fill a square of
its viewport with an outline colour, takes a screenshot before and after, and finds the square: where it is gives the
viewport's origin, and its size the points a CSS pixel takes (`calibrate`). The square is drawn for a moment -- a person
watching may see it flash -- and only when the page's viewport changed since it was last found: its size, its zoom, the
way the interface is turned (`Layout.key`).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from PIL import Image, ImageChops

from sim_mirror.connectors.base import Screen, ScreenSource, Shot
from sim_mirror.perception.orientation import Interface, shaped_as
from sim_mirror.web.page import WebInspectorError, WebPage, measured

#: The side of the square drawn, in CSS pixels.
SQUARE = 120
#: How much of the square must be found, as a share of its area, for the place found to be believed.
FOUND_SHARE = 0.5
#: How far apart the square's sides may be, as a share, and still be a square.
SQUARE_SLACK = 0.15
#: How much more of the screen than the square may change between the two screenshots before it counts as moving.
MOVED_SHARE = 4.0
#: How many times the page is looked for while the screen is still moving.
ATTEMPTS = 3
#: How long to wait for a moving screen to settle before looking again.
MOVING_WAIT_S = 0.4
#: Where the square is drawn, as a share of the viewport across and down from its top-left.
PLACE = 0.3
#: How much less a way up must reach off the screen to be taken over the upright one, in points.
EDGE_SLACK_PT = 4.0
#: How far a measured scale may be from a round one and be taken as it.
SNAP = 0.0125
#: How wide the screenshots compared are, at most, in pixels.
SHOT_WIDTH = 2400
#: How long the screen is given to show the square before it is looked for, in seconds.
SETTLE_S = 0.12
#: The smallest and largest a side of a viewport is, in CSS pixels, for its page to be looked for.
SIDES = (1.0, 1e6)


@dataclass(frozen=True)
class Viewport:
    """A page's viewport, as it says: its size, its web view's, and how it is zoomed and scrolled within."""

    width: float
    height: float
    outer_width: float
    outer_height: float
    zoom: float
    offset_x: float
    offset_y: float
    title: str = ""
    url: str = ""
    #: How wide the page's document is: wider than the viewport when it overflows across.
    scroll_width: float = 0.0

    @classmethod
    def of(cls, raw: Any) -> Viewport:
        if not isinstance(raw, dict):
            raise WebInspectorError("the page did not say what its viewport is")

        def number(key: str, default: float = 0.0) -> float:
            value = raw.get(key)
            if not isinstance(value, int | float) or isinstance(value, bool):
                return default
            if not measured(value):
                raise WebInspectorError("the page's viewport has a size no page has")
            return float(value)

        return cls(
            number("iw"),
            number("ih"),
            number("ow"),
            number("oh"),
            number("vs", 1.0) or 1.0,
            number("vx"),
            number("vy"),
            str(raw.get("title") or ""),
            str(raw.get("url") or ""),
            number("sw"),
        )


@dataclass(frozen=True)
class Layout:
    """Where a page's viewport is in the interface: its top-left corner, in points, and the points one CSS pixel takes.

    A `flipped` page lies upside down in the interface as SimMirror reads it -- its corner is then its top-left's place,
    and its pixels run left and up. That happens when the interface was read turned the other way from how the app
    lies, as it can be for an app whose accessibility says nothing: the page is placed as the rest of the snapshot is,
    so its points tap where it is."""

    x: float
    y: float
    scale: float
    flipped: bool = False

    def point(self, x: float, y: float) -> tuple[float, float]:
        sign = -1.0 if self.flipped else 1.0
        return self.x + sign * x * self.scale, self.y + sign * y * self.scale

    def rect(self, rect: Any) -> tuple[float, float, float, float] | None:
        """A page's rectangle (``x``, ``y``, ``w``, ``h`` in CSS pixels) in the interface's points; None for what is no
        rectangle, or one of numbers no page measures."""
        if not isinstance(rect, dict):
            return None
        try:
            x, y, w, h = (float(rect[key]) for key in ("x", "y", "w", "h"))
        except (KeyError, OverflowError, TypeError, ValueError):
            return None
        if not all(measured(value) for value in (x, y, w, h)):
            return None
        if self.flipped:
            x, y = x + w, y + h
        left, top = self.point(x, y)
        return left, top, w * self.scale, h * self.scale

    @staticmethod
    def key(viewport: Viewport, interface: Interface) -> tuple[Any, ...]:
        """What a layout found holds for: a page whose viewport and interface are as they were then."""
        return (
            viewport.width,
            viewport.height,
            viewport.outer_width,
            viewport.outer_height,
            viewport.zoom,
            viewport.offset_x,
            viewport.offset_y,
            interface.orientation,
        )


def _picture(shot: Shot) -> Image.Image:
    try:
        with Image.open(BytesIO(shot.jpeg)) as image:
            return image.convert("RGB")
    except (OSError, ValueError, SyntaxError) as exc:
        raise WebInspectorError("the screenshot taken to find the page could not be read") from exc


class ScreenMoving(WebInspectorError):
    """More of the screen changed than the square drawn: it was still moving, as a turn or a scroll does."""


def find_square(before: Shot, after: Shot) -> tuple[float, float, float, float] | None:
    """Where the outline colour appeared between two screenshots of the same size, as a share of the picture
    (left, top, width, height), or None when no square of it did."""
    first, second = _picture(before), _picture(after)
    if first.size != second.size:
        return None
    changed = ImageChops.difference(first, second).convert("L").point(lambda value: 255 if value > 48 else 0)
    red, green, blue = second.split()
    magenta = ImageChops.multiply(
        ImageChops.multiply(red.point(lambda v: 255 if v > 170 else 0), blue.point(lambda v: 255 if v > 170 else 0)),
        green.point(lambda v: 255 if v < 110 else 0),
    )
    mask = ImageChops.multiply(changed, magenta)
    box = mask.getbbox()
    if box is None:
        return None
    left, top, right, bottom = box
    width, height = right - left, bottom - top
    moved = changed.getbbox()
    if moved is not None and (moved[2] - moved[0]) * (moved[3] - moved[1]) > MOVED_SHARE * max(width * height, 1):
        raise ScreenMoving("the screen was still changing while the page was looked for")
    if width <= 2 or height <= 2 or abs(width - height) > SQUARE_SLACK * max(width, height):
        return None
    filled = sum(mask.crop(box).histogram()[255:]) / (width * height)
    if filled < FOUND_SHARE:
        return None
    pictured_w, pictured_h = second.size
    return left / pictured_w, top / pictured_h, width / pictured_w, height / pictured_h


async def calibrate(
    page: WebPage,
    viewport: Viewport,
    source: ScreenSource,
    interface: Interface,
    *,
    sleep: Any = asyncio.sleep,
) -> Layout:
    """Where the page's viewport is in the interface, found by drawing a square in its middle (`find_square`)."""
    if viewport.width <= 0 or viewport.height <= 0:
        raise WebInspectorError("the page's viewport has no size: its web view may not be on screen")
    if not all(SIDES[0] <= side <= SIDES[1] for side in (viewport.width, viewport.height)):
        raise WebInspectorError("the page's viewport has a size no page has")
    side = min(SQUARE, viewport.width / 3, viewport.height / 3)
    # Off the middle, so a page upside down in the interface is told from one upright.
    x, y = viewport.width * PLACE - side / 2, viewport.height * PLACE - side / 2
    screen: Screen = interface.device
    width = interface.device_width(min(SHOT_WIDTH, screen.width_px), None)
    attempt = 0
    while True:
        attempt += 1
        before = await source.screenshot(max_width=width, quality=90)
        try:
            await page.highlight(x, y, side, side)
            await sleep(SETTLE_S)
            after = await source.screenshot(max_width=width, quality=90)
        finally:
            await page.hide()
        if not interface.turned:
            # simctl's screenshot turns with the device: one turned since the interface was read is pictured so.
            interface = Interface(shaped_as(screen, after.width, after.height))
        try:
            found = await asyncio.to_thread(
                find_square, await interface.upright(before, quality=90), await interface.upright(after, quality=90)
            )
            break
        except ScreenMoving:
            if attempt == ATTEMPTS:
                raise
            await sleep(MOVING_WAIT_S)
    if found is None:
        raise WebInspectorError(
            "the page's web view could not be found on the screen: the square drawn in its middle was not seen -- it "
            "may be covered, off screen, or the screen may not have been redrawn"
        )
    return placed(found, viewport, side, interface.screen.width_pt, interface.screen.height_pt)


def placed(
    found: tuple[float, float, float, float], viewport: Viewport, side: float, across: float, down: float
) -> Layout:
    """The layout a square `found` (as `find_square` answers) says, of the two ways up it could be: the one whose
    viewport lies on the screen."""
    left, top, wide, high = found
    scale = snapped((wide * across + high * down) / 2 / side)
    # The square's middle, which a blurred edge moves least.
    middle_x, middle_y = (left + wide / 2) * across, (top + high / 2) * down
    to_x, to_y = viewport.width * PLACE * scale, viewport.height * PLACE * scale
    upright = Layout(middle_x - to_x, middle_y - to_y, scale)
    flipped = Layout(middle_x + to_x, middle_y + to_y, scale, flipped=True)
    width, height = viewport.width * scale, viewport.height * scale

    def outside(layout: Layout) -> float:
        x0 = layout.x - width if layout.flipped else layout.x
        y0 = layout.y - height if layout.flipped else layout.y
        return max(0.0, -x0) + max(0.0, -y0) + max(0.0, x0 + width - across) + max(0.0, y0 + height - down)

    return flipped if outside(flipped) + EDGE_SLACK_PT < outside(upright) else upright


def snapped(scale: float) -> float:
    """A measured scale, put on the twentieth it is within `SNAP` of: a web view is drawn at a round zoom, and an
    edge in a scaled screenshot blurs by a pixel."""
    near = round(scale * 20) / 20
    return near if near > 0 and abs(scale - near) <= SNAP * near else scale
