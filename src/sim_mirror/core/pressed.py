# SPDX-License-Identifier: Apache-2.0
"""A pressed state, proven: a finger held on an element while its picture is taken, then lifted.

A control that tints, scales or highlights while it is pressed shows that state only while a finger is down, and a
screenshot taken after a tap or during a long press races the gesture. ``{"press": T, "hold_ms": 400, "capture":
true}`` plays it in order instead: a picture of the screen at rest, the finger down on T, ``hold_ms`` held, the
pressed picture or pictures (``capture``'s ``frames``, ``interval_ms`` apart) taken while the finger is still down, and
only then the finger lifted. The answer carries the pressed picture, a crop of the element at rest beside it pressed,
and how much of the element -- and of the screen -- changed between the two.

Holding a finger across a screenshot needs input that sends each touch as it comes: the native helper and idb on a
simulator, scrcpy on Android (each says so with ``holds_touch``), or adb's ``input motionevent`` (`TouchHolder`).
WebDriverAgent plays a real device's touch whole, as one request, and a macOS app's click is one command: there the
step is refused before anything plays, saying why.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any, Protocol, runtime_checkable

from PIL import Image

from sim_mirror.connectors.base import Crop, HidEvent, Shot
from sim_mirror.perception.motion.frames import Rect, change, decode
from sim_mirror.perception.orientation import Interface
from sim_mirror.validation import Invalid, whole

#: How long a pressed-state step holds by default, and the most and least it may.
HOLD_MS = 300
HOLD_BOUNDS = (0, 5000)
#: How many pressed pictures a capture takes at most, how far apart, and how wide each is.
FRAMES_BOUNDS = (1, 6)
INTERVAL_BOUNDS = (50, 2000)
INTERVAL_MS = 100
WIDTH_BOUNDS = (160, 1200)
WIDTH = 400
QUALITY = 80
#: How far around the element the rest-and-pressed crop reaches, in points, and the gap between its halves in pixels.
MARGIN_PT = 8.0
GAP_PX = 6
#: What a capture may say beside ``frames``.
CAPTURE_KEYS = frozenset({"frames", "interval_ms", "width"})

NOT_HELD = (
    "a pressed-state capture holds a finger down across a screenshot, and {how} plays a touch whole; use a simulator "
    "(the native helper or idb) or Android, or tap and take a screenshot instead"
)


@runtime_checkable
class TouchHolder(Protocol):
    """Input that puts a finger down, and lifts it, one command each -- adb's ``input motionevent`` -- rather than
    streaming touches (``holds_touch``)."""

    async def touch(self, event: HidEvent) -> None:
        """Put the finger down, or lift it, at the event's point on the device's screen."""
        ...


@dataclass(frozen=True)
class CaptureSpec:
    """What a pressed-state step takes pictures of: how many, how far apart, and how wide."""

    frames: int = 1
    interval_ms: int = INTERVAL_MS
    width: int = WIDTH


def parse(step: Mapping[str, Any]) -> tuple[int, CaptureSpec | None]:
    """A pressed-state step's hold, in milliseconds, and what it captures. Raises ValueError saying what is wrong."""
    try:
        hold = whole(step.get("hold_ms"), HOLD_MS, HOLD_BOUNDS, "hold_ms")
        capture = step.get("capture", False)
        if capture is False:
            return hold, None
        if capture is True:
            return hold, CaptureSpec()
        if not isinstance(capture, dict) or not set(capture) <= CAPTURE_KEYS:
            raise ValueError(
                'capture is true, or {"frames": 1-6, "interval_ms": 50-2000, "width": 160-1200} to take more or '
                "finer pictures"
            )
        return hold, CaptureSpec(
            frames=whole(capture.get("frames"), 1, FRAMES_BOUNDS, "frames", "pictures"),
            interval_ms=whole(capture.get("interval_ms"), INTERVAL_MS, INTERVAL_BOUNDS, "interval_ms"),
            width=whole(capture.get("width"), WIDTH, WIDTH_BOUNDS, "width", "pixels"),
        )
    except Invalid as exc:
        raise ValueError(str(exc)) from None


def refusal(sink: object, kind: str) -> str | None:
    """Why this device's input cannot hold a finger across a screenshot, or None when it can."""
    if kind == "mac":
        return NOT_HELD.format(how="a macOS app's input")
    if getattr(sink, "holds_touch", False) is True or isinstance(sink, TouchHolder):
        return None
    if kind == "physical":
        return NOT_HELD.format(how="WebDriverAgent")
    return NOT_HELD.format(how="this device's input")


@dataclass(frozen=True)
class Held:
    """A finger to hold: where, in the interface's points, for how long, what to capture, and the part of the
    interface the element covers -- for its crop and how much of it changed."""

    x: float
    y: float
    hold_ms: int
    capture: CaptureSpec | None
    area: Crop
    #: How the answer names what was pressed: its ref, label and point, or the point.
    named: str = ""


@dataclass
class Pressed:
    """What a held finger showed: the pressed pictures and when each was taken after the finger went down, the
    picture at rest, and how much changed."""

    named: str
    hold_ms: int
    pictures: list[Shot] = field(default_factory=list)
    at_ms: list[int] = field(default_factory=list)
    rest: Shot | None = None
    #: The share of the element's pixels, and of the screen's, that changed from rest to the first pressed picture.
    element_changed: float | None = None
    screen_changed: float | None = None
    #: The element at rest beside it pressed, as a PNG; None when either picture could not be read.
    comparison: bytes | None = None
    #: The step's number in its batch.
    step: int = 0

    def line(self) -> str:
        """How the answer's step line goes on, after the step itself."""
        if not self.pictures:
            return ""
        times = ", ".join(f"+{at}ms" for at in self.at_ms)
        said = f"; pressed picture{'s' if len(self.pictures) > 1 else ''} at {times} after the finger went down"
        if self.element_changed is not None and self.screen_changed is not None:
            said += (
                f", {self.element_changed * 100:.1f}% of the element changed from rest "
                f"({self.screen_changed * 100:.1f}% of the screen)"
            )
        return said

    def to_json(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "target": self.named,
            "hold_ms": self.hold_ms,
            "pictures": len(self.pictures),
            "at_ms": self.at_ms,
            "element_changed_pct": None if self.element_changed is None else round(self.element_changed * 100, 2),
            "screen_changed_pct": None if self.screen_changed is None else round(self.screen_changed * 100, 2),
        }


Screenshot = Callable[[int], Awaitable[Shot]]


async def hold(
    sink: object,
    interface: Interface,
    held: Held,
    *,
    screenshot: Screenshot,
    sleep: Callable[[float], Awaitable[None]],
    clock: Callable[[], float],
) -> Pressed:
    """Hold a finger on `held`'s point for its time, taking its pictures while it is down, then lift it. `screenshot`
    takes one upright picture of the whole interface at a width. Raises `ConnectorError` as the input or the screen
    does."""
    pressed = Pressed(held.named, held.hold_ms)
    spec = held.capture
    if spec is not None:
        pressed.rest = await screenshot(spec.width)
    down = HidEvent.touch("down", held.x, held.y)
    up = HidEvent.touch("up", held.x, held.y)

    async def during() -> None:
        went_down = clock()
        await sleep(held.hold_ms / 1000)
        if spec is None:
            return
        for index in range(spec.frames):
            if index:
                await sleep(spec.interval_ms / 1000)
            asked = clock()
            shot = await screenshot(spec.width)
            pressed.at_ms.append(round(((asked + clock()) / 2 - went_down) * 1000))
            pressed.pictures.append(shot)

    if getattr(sink, "holds_touch", False) is True:

        async def events() -> AsyncIterator[HidEvent]:
            yield down
            await during()
            yield up

        await sink.hid(interface.events(events()))  # type: ignore[attr-defined]
    else:
        assert isinstance(sink, TouchHolder), "refusal() let through only input that holds a touch"
        await sink.touch(interface.event(down))
        try:
            await during()
        finally:
            await sink.touch(interface.event(up))
    if spec is not None and pressed.rest is not None and pressed.pictures:
        await asyncio.to_thread(_compare, pressed, held.area, interface.screen.width_pt)
    return pressed


def _scale(shot: Shot, width_pt: float) -> float:
    return shot.width / width_pt if width_pt else 1.0


def _compare(pressed: Pressed, area: Crop, width_pt: float) -> None:
    """How much the element and the screen changed from rest to pressed, and the two side by side."""
    assert pressed.rest is not None
    first = pressed.pictures[0]
    try:
        rest = decode(pressed.rest.jpeg)
        now = decode(first.jpeg, size=rest.size)
    except ValueError:
        return
    scale = _scale(pressed.rest, width_pt)
    rect = Rect(area.x, area.y, area.width, area.height).scaled(scale)
    pressed.element_changed = change(rest, now, rect).share
    pressed.screen_changed = change(rest, now).share
    try:
        pressed.comparison = _side_by_side(pressed.rest.jpeg, first.jpeg, rect, MARGIN_PT * scale)
    except (OSError, ValueError):
        pressed.comparison = None


def _side_by_side(rest: bytes, now: bytes, rect: Rect, margin: float) -> bytes | None:
    """The element's part of each picture, rest on the left and pressed on the right, as a PNG."""
    with Image.open(BytesIO(rest)) as before_image, Image.open(BytesIO(now)) as after_image:
        before = before_image.convert("RGB")
        after = after_image.convert("RGB").resize(before.size)
    box = Rect(rect.x - margin, rect.y - margin, rect.w + 2 * margin, rect.h + 2 * margin).box(*before.size)
    if box is None:
        return None
    left, right = before.crop(box), after.crop(box)
    sheet = Image.new("RGB", (left.width * 2 + GAP_PX, left.height), (255, 255, 255))
    sheet.paste(left, (0, 0))
    sheet.paste(right, (left.width + GAP_PX, 0))
    written = BytesIO()
    sheet.save(written, format="PNG")
    return written.getvalue()


def cropped(shot: Shot, region: Crop, width_pt: float) -> Shot:
    """A picture of the whole interface cut to a region of it, in points."""
    scale = _scale(shot, width_pt)
    with Image.open(BytesIO(shot.jpeg)) as image:
        box = Rect(region.x, region.y, region.width, region.height).scaled(scale).box(*image.size)
        if box is None:
            return shot
        part = image.convert("RGB").crop(box)
    written = BytesIO()
    part.save(written, format="JPEG", quality=QUALITY)
    return Shot(written.getvalue(), part.width, part.height)
