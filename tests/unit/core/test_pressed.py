# SPDX-License-Identifier: Apache-2.0
"""A pressed state, proven: rest, the finger down, held, pictures while it is down, then lifted -- streamed through
input that holds a touch, or one command each through a `TouchHolder` -- and refused where input plays a touch whole."""

from __future__ import annotations

from collections.abc import AsyncIterable
from io import BytesIO
from typing import Any

import pytest
from PIL import Image

from sim_mirror.connectors.base import Crop, HidEvent, Screen, Shot
from sim_mirror.core import pressed
from sim_mirror.core.pressed import CaptureSpec, Held, Pressed, cropped, hold, parse, refusal
from sim_mirror.perception.orientation import Interface
from sim_mirror.testing.pictures import picture

#: A 160-pixel picture of a 402-point phone, as `picture` paints them.
PHONE = Screen(width_px=1206, height_px=2622, width_pt=402, height_pt=874, scale=3.0)
INTERFACE = Interface(PHONE)
REST = picture()
#: The element -- 40x20 pixels at (40, 40) -- dark while it is pressed.
PRESSED = picture(boxes=[(40, 40, 40, 20, 0)])
#: The element's area in points: 160 pixels across 402 points.
AREA = Crop(40 * 402 / 160, 40 * 402 / 160, 40 * 402 / 160, 20 * 402 / 160)


class Clock:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.slept.append(round(seconds, 3))
        self.now += seconds


class Pictures:
    """A screenshot callable: rest first, then the pressed picture, each taking 10ms on the clock."""

    def __init__(self, clock: Clock, shots: list[bytes]) -> None:
        self.clock, self.shots = clock, shots
        self.widths: list[int] = []
        self.log: list[str]

    async def __call__(self, width: int) -> Shot:
        self.widths.append(width)
        self.clock.now += 0.01
        jpeg = self.shots[min(len(self.widths) - 1, len(self.shots) - 1)]
        self.log.append("shot")
        return Shot(jpeg, 160, 348)


class Streaming:
    holds_touch = True

    def __init__(self, log: list[str]) -> None:
        self.log = log

    async def hid(self, events: AsyncIterable[HidEvent]) -> None:
        async for event in events:
            self.log.append(event.phase)


class Holder:
    def __init__(self, log: list[str]) -> None:
        self.log = log
        self.points: list[tuple[float, float]] = []

    async def touch(self, event: HidEvent) -> None:
        self.log.append(event.phase)
        self.points.append((event.x, event.y))


class Batching:
    """Input that plays a stroke whole, as WebDriverAgent does."""

    async def hid(self, events: AsyncIterable[HidEvent]) -> None:  # pragma: no cover - never played
        raise AssertionError


ONE = CaptureSpec()


def held(capture: CaptureSpec | None = ONE, area: Crop = AREA, hold_ms: int = 300) -> Held:
    return Held(100.0, 120.0, hold_ms, capture, area, 'e2 "Press me" (100,120)')


def rig(sink_kind: type[Any], shots: list[bytes]) -> tuple[Clock, Pictures, Any, list[str]]:
    clock = Clock()
    log: list[str] = []
    shooter = Pictures(clock, shots)
    shooter.log = log
    return clock, shooter, sink_kind(log), log


# -- parse -------------------------------------------------------------------------------------------------------


def test_a_held_press_says_how_long_and_what_it_captures() -> None:
    assert parse({"press": "e2"}) == (pressed.HOLD_MS, None)
    assert parse({"press": "e2", "hold_ms": 0, "capture": False}) == (0, None)
    assert parse({"press": "e2", "capture": True}) == (pressed.HOLD_MS, CaptureSpec())
    assert parse({"press": "e2", "hold_ms": 450, "capture": {"frames": 3, "interval_ms": 60, "width": 300}}) == (
        450,
        CaptureSpec(3, 60, 300),
    )
    assert parse({"press": "e2", "capture": {}}) == (pressed.HOLD_MS, CaptureSpec())


@pytest.mark.parametrize(
    ("step", "message"),
    [
        ({"hold_ms": 6000}, "hold_ms"),
        ({"hold_ms": "long"}, "hold_ms"),
        ({"capture": "yes"}, "capture is true, or"),
        ({"capture": {"frames": 2, "zoom": 2}}, "capture is true, or"),
        ({"capture": {"frames": 9}}, "frames"),
        ({"capture": {"interval_ms": 10}}, "interval_ms"),
        ({"capture": {"width": 5000}}, "width"),
    ],
)
def test_a_malformed_held_press_says_why(step: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse({"press": "e2", **step})


# -- refusal -----------------------------------------------------------------------------------------------------


def test_only_input_that_holds_a_touch_may_hold_a_finger() -> None:
    assert refusal(Streaming([]), "simulator") is None
    assert refusal(Holder([]), "android") is None
    mac = refusal(Streaming([]), "mac")
    assert mac is not None and "a macOS app's input plays a touch whole" in mac
    device = refusal(Batching(), "physical")
    assert device is not None and "WebDriverAgent plays a touch whole" in device
    other = refusal(Batching(), "simulator")
    assert other is not None and "this device's input plays a touch whole" in other


# -- hold --------------------------------------------------------------------------------------------------------


async def test_a_streamed_hold_takes_rest_then_pictures_while_the_finger_is_down() -> None:
    clock, shooter, sink, log = rig(Streaming, [REST, PRESSED])
    found = await hold(sink, INTERFACE, held(), screenshot=shooter, sleep=clock.sleep, clock=clock)
    assert log == ["shot", "down", "shot", "up"]
    assert clock.slept == [0.3]
    assert shooter.widths == [pressed.WIDTH, pressed.WIDTH]
    assert found.rest is not None and found.rest.jpeg == REST
    assert [shot.jpeg for shot in found.pictures] == [PRESSED]
    # Half way through taking the picture, after the hold.
    assert found.at_ms == [305]
    assert found.element_changed is not None and found.element_changed > 0.9
    assert found.screen_changed is not None and 0 < found.screen_changed < 0.05
    assert found.comparison is not None
    with Image.open(BytesIO(found.comparison)) as sheet:
        assert sheet.format == "PNG"
        assert sheet.width > sheet.height
    assert found.line().startswith("; pressed picture at +305ms after the finger went down, ")
    assert "% of the element changed from rest" in found.line()
    found.step = 2
    assert found.to_json() == {
        "step": 2,
        "target": 'e2 "Press me" (100,120)',
        "hold_ms": 300,
        "pictures": 1,
        "at_ms": [305],
        "element_changed_pct": round(found.element_changed * 100, 2),
        "screen_changed_pct": round(found.screen_changed * 100, 2),
    }


async def test_a_touch_holder_puts_the_finger_down_and_lifts_it_one_command_each() -> None:
    clock, shooter, sink, log = rig(Holder, [REST, PRESSED, PRESSED, REST])
    found = await hold(
        sink, INTERFACE, held(CaptureSpec(frames=3, interval_ms=100, width=200)), screenshot=shooter,
        sleep=clock.sleep, clock=clock,
    )  # fmt: skip
    assert log == ["shot", "down", "shot", "shot", "shot", "up"]
    assert sink.points == [(100.0, 120.0), (100.0, 120.0)]
    assert clock.slept == [0.3, 0.1, 0.1]
    assert found.at_ms == [305, 415, 525]
    assert len(found.pictures) == 3
    assert found.line().startswith("; pressed pictures at +305ms, +415ms, +525ms after the finger went down")


async def test_the_finger_is_lifted_even_when_a_picture_fails() -> None:
    clock = Clock()
    log: list[str] = []
    sink = Holder(log)
    calls = 0

    async def failing(width: int) -> Shot:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("the screen went away")
        return Shot(REST, 160, 348)

    with pytest.raises(OSError, match="went away"):
        await hold(sink, INTERFACE, held(), screenshot=failing, sleep=clock.sleep, clock=clock)
    assert log == ["down", "up"]


async def test_a_hold_that_captures_nothing_only_holds() -> None:
    clock, shooter, sink, log = rig(Streaming, [REST])
    found = await hold(sink, INTERFACE, held(None, hold_ms=0), screenshot=shooter, sleep=clock.sleep, clock=clock)
    assert log == ["down", "up"]
    assert found.pictures == [] and found.rest is None
    assert found.line() == ""
    assert found.to_json()["element_changed_pct"] is None and found.to_json()["screen_changed_pct"] is None


async def test_pictures_that_cannot_be_read_are_kept_without_a_comparison() -> None:
    clock, shooter, sink, _ = rig(Streaming, [b"not a jpeg", PRESSED])
    found = await hold(sink, INTERFACE, held(), screenshot=shooter, sleep=clock.sleep, clock=clock)
    assert len(found.pictures) == 1
    assert found.element_changed is None and found.comparison is None
    # Only when the share is known does the line say it.
    assert found.line() == "; pressed picture at +305ms after the finger went down"


async def test_an_element_off_the_picture_is_compared_without_its_crop() -> None:
    clock, shooter, sink, _ = rig(Streaming, [REST, PRESSED])
    off = Crop(5000.0, 5000.0, 10.0, 10.0)
    found = await hold(sink, INTERFACE, held(area=off), screenshot=shooter, sleep=clock.sleep, clock=clock)
    assert found.screen_changed is not None and found.comparison is None


async def test_a_comparison_that_fails_to_draw_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: Any) -> bytes:
        raise OSError("no room")

    monkeypatch.setattr(pressed, "_side_by_side", broken)
    clock, shooter, sink, _ = rig(Streaming, [REST, PRESSED])
    found = await hold(sink, INTERFACE, held(), screenshot=shooter, sleep=clock.sleep, clock=clock)
    assert found.element_changed is not None and found.comparison is None


def test_a_screen_with_no_width_scales_by_one() -> None:
    assert pressed._scale(Shot(REST, 160, 348), 0) == 1.0


# -- cropped -----------------------------------------------------------------------------------------------------


def test_a_picture_is_cut_to_a_region_in_points() -> None:
    shot = Shot(PRESSED, 160, 348)
    part = cropped(shot, AREA, 402)
    assert (part.width, part.height) == (40, 20)
    with Image.open(BytesIO(part.jpeg)) as image:
        assert image.format == "JPEG"
    # A region off the picture leaves it whole.
    assert cropped(shot, Crop(9000.0, 9000.0, 5.0, 5.0), 402) is shot


def test_pressed_without_pictures_says_nothing_more() -> None:
    assert Pressed("e1", 100).line() == ""
