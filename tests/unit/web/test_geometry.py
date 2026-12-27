# SPDX-License-Identifier: Apache-2.0
"""Where a page is on the screen, found from the square its inspector draws: upright, upside down in the interface,
pictured turned, on a screen still moving, and not at all."""

from __future__ import annotations

from typing import Any

import pytest

from sim_mirror.connectors.base import Screen, Shot
from sim_mirror.perception.orientation import Interface
from sim_mirror.testing.web import ShotSource, square_shot
from sim_mirror.web import geometry
from sim_mirror.web.geometry import Layout, ScreenMoving, Viewport, calibrate, find_square, placed, snapped
from sim_mirror.web.page import ConsoleMessage, PageInfo, WebInspectorError

PHONE = Screen(402, 874, 402, 874, 1.0)
VIEWPORT = Viewport(402, 778, 402, 874, 1.0, 0.0, 0.0, "", "", 402)


class Outlined:
    """A page that remembers what it was asked to outline."""

    info = PageInfo("PID:1/1", "App", "", 1, "", "")
    alive = True

    def __init__(self) -> None:
        self.drawn: list[tuple[float, float, float, float]] = []
        self.hidden = 0

    async def evaluate(self, expression: str) -> Any:
        return None

    async def highlight(self, x: float, y: float, width: float, height: float) -> None:
        self.drawn.append((x, y, width, height))

    async def hide(self) -> None:
        self.hidden += 1

    async def console(self) -> list[ConsoleMessage]:
        return []

    async def close(self) -> None:
        return None


async def no_wait(seconds: float) -> None:
    return None


def blank() -> Shot:
    return square_shot(402, 874)


async def test_an_upright_page_under_a_bar_is_found_where_it_is() -> None:
    page = Outlined()
    source = ShotSource([blank(), square_shot(402, 874, (61, 235, 120))])
    layout = await calibrate(page, VIEWPORT, source, Interface(PHONE), sleep=no_wait)
    assert (round(layout.x), round(layout.y), layout.scale, layout.flipped) == (0, 62, 1.0, False)
    assert page.drawn == [(pytest.approx(60.6), pytest.approx(173.4), 120, 120)] and page.hidden == 1
    assert source.asked == [(402, 90), (402, 90)]
    assert layout.rect({"x": 16, "y": 68, "w": 240, "h": 44}) == pytest.approx((16, 130, 240, 44), abs=1)
    assert layout.point(0, 0) == pytest.approx((0, 62), abs=1)


async def test_a_page_upside_down_in_the_interface_is_placed_as_the_interface_reads() -> None:
    source = ShotSource([blank(), square_shot(402, 874, (221, 547, 120))])
    layout = await calibrate(Outlined(), VIEWPORT, source, Interface(PHONE), sleep=no_wait)
    assert layout.flipped and (round(layout.x), round(layout.y)) == (402, 840)
    assert layout.rect({"x": 0, "y": 0, "w": 100, "h": 20}) == pytest.approx((302, 820, 100, 20), abs=1)


async def test_a_device_pictured_turned_is_read_in_the_shape_its_picture_has() -> None:
    wide = Viewport(874, 380, 874, 402, 1.0, 0.0, 0.0, "", "", 874)
    side = min(geometry.SQUARE, 874 / 3, 380 / 3)
    left, top = round(874 * 0.3 - side / 2), round(22 + 380 * 0.3 - side / 2)
    source = ShotSource(
        [square_shot(402, 874, turned=True), square_shot(402, 874, (left, top, round(side)), turned=True)]
    )
    layout = await calibrate(Outlined(), wide, source, Interface(PHONE), sleep=no_wait)
    assert (round(layout.x), round(layout.y), layout.scale) == (0, 22, 1.0)


async def test_a_turned_interface_is_read_upright() -> None:
    wide = Viewport(874, 402, 874, 402, 1.0, 0.0, 0.0, "", "", 874)
    source = ShotSource([blank(), square_shot(402, 874, (141, 377, 120))])
    layout = await calibrate(Outlined(), wide, source, Interface(PHONE, "landscape_left"), sleep=no_wait)
    assert layout.scale == 1.0


async def test_a_screen_still_moving_is_looked_at_again_and_said_when_it_never_stops() -> None:
    moving = square_shot(402, 874, (61, 235, 120), noise=(0, 400, 402, 474))
    source = ShotSource([blank(), moving, blank(), square_shot(402, 874, (61, 235, 120))])
    layout = await calibrate(Outlined(), VIEWPORT, source, Interface(PHONE), sleep=no_wait)
    assert round(layout.y) == 62
    source = ShotSource([blank(), moving, blank(), moving, blank(), moving])
    with pytest.raises(ScreenMoving, match="still changing"):
        await calibrate(Outlined(), VIEWPORT, source, Interface(PHONE), sleep=no_wait)


async def test_a_page_whose_square_is_not_seen_or_whose_viewport_has_no_size_is_said() -> None:
    page = Outlined()
    with pytest.raises(WebInspectorError, match="could not be found on the screen"):
        await calibrate(page, VIEWPORT, ShotSource([blank()]), Interface(PHONE), sleep=no_wait)
    assert page.hidden == 1
    empty = Viewport(0, 0, 0, 0, 1.0, 0.0, 0.0, "", "", 0)
    with pytest.raises(WebInspectorError, match="viewport has no size"):
        await calibrate(page, empty, ShotSource([blank()]), Interface(PHONE), sleep=no_wait)
    for width, height in ((5e-324, 700), (402, 1e9)):
        with pytest.raises(WebInspectorError, match="a size no page has"):
            await calibrate(
                page, Viewport(width, height, 0, 0, 1, 0, 0), ShotSource([blank()]), Interface(PHONE), sleep=no_wait
            )


def test_only_a_filled_square_that_appeared_is_found() -> None:
    assert find_square(blank(), square_shot(402, 874, (10, 10, 50))) == pytest.approx(
        (10 / 402, 10 / 874, 50 / 402, 50 / 874), abs=0.01
    )
    assert find_square(blank(), square_shot(300, 874, (10, 10, 50))) is None
    assert find_square(blank(), square_shot(402, 874, (10, 10, 2))) is None
    tall = square_shot(402, 874)
    from io import BytesIO

    from PIL import Image, ImageDraw

    def drawn(boxes: list[tuple[int, int, int, int]]) -> Shot:
        picture = Image.new("RGB", (402, 874), (255, 255, 255))
        draw = ImageDraw.Draw(picture)
        for box in boxes:
            draw.rectangle(box, fill=(255, 0, 255))
        out = BytesIO()
        picture.save(out, format="JPEG", quality=95)
        return Shot(out.getvalue(), 402, 874)

    assert find_square(tall, drawn([(10, 10, 60, 200)])) is None
    assert find_square(tall, drawn([(10, 10, 20, 20), (90, 90, 100, 100)])) is None
    with pytest.raises(WebInspectorError, match="could not be read"):
        find_square(Shot(b"not a jpeg", 1, 1), tall)


def test_the_viewport_is_read_from_what_the_page_says() -> None:
    said = {
        "iw": 402,
        "ih": 778,
        "ow": 402,
        "oh": 874,
        "vs": 0,
        "vx": 1,
        "vy": True,
        "title": "T",
        "url": "u",
        "sw": 536,
    }
    viewport = Viewport.of(said)
    assert (viewport.width, viewport.zoom, viewport.offset_x, viewport.offset_y, viewport.scroll_width) == (
        402,
        1.0,
        1,
        0,
        536,
    )
    assert (viewport.title, viewport.url) == ("T", "u")
    with pytest.raises(WebInspectorError, match="did not say what its viewport is"):
        Viewport.of(None)
    for number in (10**400, float("inf"), float("nan"), -1e13):
        with pytest.raises(WebInspectorError, match="a size no page has"):
            Viewport.of({**said, "vx": number})


def test_a_layout_places_rectangles_and_says_what_it_holds_for() -> None:
    layout = Layout(10, 20, 2.0)
    assert layout.rect({"x": 1, "y": 2, "w": 3, "h": 4}) == (12, 24, 6, 8)
    for number in (10**400, float("inf"), float("nan"), 1.7e308):
        assert layout.rect({"x": 1, "y": number, "w": 3, "h": 4}) is None
    assert (
        layout.rect(None) is None
        and layout.rect({"x": 1}) is None
        and layout.rect({"x": "a", "y": 1, "w": 1, "h": 1}) is None
    )
    assert Layout.key(VIEWPORT, Interface(PHONE)) != Layout.key(VIEWPORT, Interface(PHONE, "landscape_left"))
    assert snapped(1.01) == 1.0 and snapped(1.2) == 1.2 and snapped(0.41) == 0.41 and snapped(0.0) == 0.0


def test_of_the_two_ways_up_the_one_on_the_screen_is_taken() -> None:
    found = (60 / 402, 235 / 874, 120 / 402, 120 / 874)
    assert not placed(found, VIEWPORT, 120, 402, 874).flipped
