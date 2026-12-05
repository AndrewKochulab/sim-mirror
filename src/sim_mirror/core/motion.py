# SPDX-License-Identifier: Apache-2.0
"""Capturing motion: pictures of a device's screen taken as fast as asked while an agent's steps play, until the
screen holds still.

A capture asks the device's connector for screenshots on a schedule -- `fps` a second, `width` pixels across, turned
upright as the app's interface lies -- each kept with the time it was taken: half way between asking and getting it.
They are the connector's own screenshots, so it works wherever `sim_screenshot` does, as fast as the connector takes
them; the pictures a second it managed are in the report. Screenshots and touches take separate ways to the device,
so taking pictures does not hold a gesture back.

The capture runs in three parts. **Before**: pictures for `before_s`, so the report sees the screen still first.
**Steps**: the agent's steps play (`AgentActions.perform`), while the device's event bus says when each gesture began
and ended. **Settling**: pictures go on until the screen has held still for `settle_s` since the steps ended and since
it last changed, or until `max_s` after the capture began, when it is said not to have settled. A part of the screen
left out of the analysis is left out of settling too, so a blinking caret does not keep a capture going.

**Elements followed by their bounds** (``{"ref": "e4"}`` in `sim_motion`'s ``track``) are read from the screen's
element tree beside the pictures, over and over for as long as pictures are taken: each read is kept with its time and
each element's bounds, and the analysis places the element in each picture between the reads either side of it
(`perception.motion.analysis`). A read takes as long as the connector takes to read the tree -- tens of milliseconds
through the native helper -- so there are fewer reads than pictures, and the report says how many and how far apart.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from PIL import Image

from sim_mirror.connectors.base import ConnectorError, Crop
from sim_mirror.core.actions import Acted, ActionError
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.perception.motion.analysis import NOISE, Frame, Gesture
from sim_mirror.perception.motion.frames import PictureUnreadable, Rect, change, decode, masked

#: A capture's screenshot quality: enough that JPEG noise stays under `frames.LEVEL`.
QUALITY = 80
#: The most pictures one capture keeps, whatever its rate and length.
FRAMES_MAX = 2400
#: The gestures a capture times; a look at the screen is not one.
UNTIMED = frozenset({"look"})
#: The most reads of the element tree one capture keeps.
READS_MAX = 2400

#: Reads where each followed element is, by ref: None for one no longer on screen.
BoundsReader = Callable[[], Awaitable[dict[str, Crop | None]]]


@dataclass
class Captured:
    """What a capture took: its pictures, the gestures played, whether the screen settled, and what the steps did."""

    frames: list[Frame] = field(default_factory=list)
    gestures: list[Gesture] = field(default_factory=list)
    settled: bool = False
    acted: Acted | None = None
    #: The pictures' pixels per point of the app's interface.
    scale: float = 1.0
    #: Why taking pictures stopped early, when it did.
    trouble: str = ""
    #: The first picture's time on the capture's clock, before every time was made relative to it.
    started: float = 0.0
    #: Each read of the followed elements' bounds: its time, in seconds from the first picture, and each by ref.
    reads: list[tuple[float, dict[str, Crop | None]]] = field(default_factory=list)
    #: Why reading the elements' bounds stopped early, when it did.
    reads_trouble: str = ""


class MotionCapture:
    """Takes a device's pictures while steps play. One per capture."""

    def __init__(
        self,
        instance: DeviceInstance,
        *,
        width: int,
        fps: int,
        ignore: Sequence[Rect] = (),
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        bounds: BoundsReader | None = None,
    ) -> None:
        if instance.session is None or instance.interface is None:
            raise ActionError(f"the device is not ready yet (it is {instance.state}); try again in a moment")
        self._instance = instance
        self._width = width
        self._interval = 1.0 / fps
        #: Parts left out, in points; made pixels once the first picture says its size.
        self._ignore = list(ignore)
        self._left_out: list[Rect] = []
        self._clock = clock
        self._sleep = sleep
        self._captured = Captured()
        self._previous: Image.Image | None = None
        self._size: tuple[int, int] | None = None
        self._began = 0.0
        self._last_change = 0.0
        self._tick = asyncio.Event()
        self._stopped = False
        self._bounds = bounds

    async def run(
        self,
        play: Callable[[], Awaitable[Acted]] | None,
        *,
        before_s: float,
        settle_s: float,
        max_s: float,
    ) -> Captured:
        """Take pictures before, while `play` plays its steps, and until the screen settles; what was taken."""
        events = self._instance.events.subscribe()
        stamped: list[tuple[float, Any]] = []
        listening = asyncio.get_running_loop().create_task(self._listen(events, stamped))
        self._began = self._last_change = self._clock()
        sampling = asyncio.get_running_loop().create_task(self._sample())
        reading = asyncio.get_running_loop().create_task(self._read_bounds()) if self._bounds is not None else None
        try:
            await self._until(lambda now: now - self._began >= before_s, sampling)
            played = self._clock()
            if play is not None:
                self._captured.acted = await play()
                played = self._clock()
            deadline = self._began + max_s
            settled = await self._until(
                lambda now: now - max(played, self._last_change) >= settle_s or now >= deadline, sampling
            )
            self._captured.settled = settled and self._clock() - max(played, self._last_change) >= settle_s
        finally:
            self._stopped = True
            for task in (sampling, listening, *((reading,) if reading is not None else ())):
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            self._instance.events.unsubscribe(events)
        if not self._captured.frames:
            raise ActionError(f"no picture of the screen was taken: {self._captured.trouble or 'none came'}")
        t0 = self._captured.frames[0].t
        self._captured.started = t0
        self._captured.gestures = _timed(stamped, t0)
        self._captured.frames = [Frame(frame.t - t0, frame.data) for frame in self._captured.frames]
        self._captured.reads = [(at - t0, found) for at, found in self._captured.reads]
        return self._captured

    async def _read_bounds(self) -> None:
        """Read the followed elements' bounds again and again, each kept with the time it was read -- half way between
        asking and having it -- no faster than pictures are taken."""
        assert self._bounds is not None
        due = self._clock()
        while not self._stopped and len(self._captured.reads) < READS_MAX:
            asked = self._clock()
            try:
                found = await self._bounds()
            except (ActionError, ConnectorError) as exc:
                self._captured.reads_trouble = str(exc)
                return
            self._captured.reads.append(((asked + self._clock()) / 2, found))
            due += self._interval
            now = self._clock()
            if due > now:
                await self._sleep(due - now)
            else:
                due = now
                await self._sleep(0)

    async def _until(self, done: Callable[[float], bool], sampling: asyncio.Task[None]) -> bool:
        """Wait, picture by picture, until `done` says so; False when taking pictures stopped first."""
        while not done(self._clock()):
            if sampling.done():
                return False
            self._tick.clear()
            waiting = asyncio.get_running_loop().create_task(self._tick.wait())
            await asyncio.wait({waiting, sampling}, return_when=asyncio.FIRST_COMPLETED)
            waiting.cancel()
        return True

    async def _listen(self, events: asyncio.Queue[Any], stamped: list[tuple[float, Any]]) -> None:
        while True:
            event = await events.get()
            stamped.append((self._clock(), event))

    async def _sample(self) -> None:
        instance = self._instance
        assert instance.session is not None and instance.interface is not None
        interface = instance.interface
        device_width = interface.device_width(self._width, None)
        due = self._clock()
        while not self._stopped and len(self._captured.frames) < FRAMES_MAX:
            asked = self._clock()
            try:
                shot = await instance.session.screen.screenshot(max_width=device_width, quality=QUALITY)
                shot = await interface.upright(shot)
                taken = (asked + self._clock()) / 2
                self._look(taken, shot.jpeg, interface.screen.width_pt)
            except (ConnectorError, PictureUnreadable) as exc:
                self._captured.trouble = str(exc)
                return
            self._captured.frames.append(Frame(taken, shot.jpeg))
            self._tick.set()
            due += self._interval
            now = self._clock()
            if due > now:
                await self._sleep(due - now)
            else:
                # Behind: carry on from now rather than racing to catch up.
                due = now
                await self._sleep(0)

    def _look(self, taken: float, jpeg: bytes, width_pt: int) -> None:
        """Note whether this picture changed from the last, for settling."""
        image = decode(jpeg, size=self._size)
        if self._size is None:
            self._size = image.size
            self._captured.scale = image.size[0] / width_pt if width_pt else 1.0
            self._left_out = [rect.scaled(self._captured.scale) for rect in self._ignore]
        flat = masked(image, self._left_out)
        if self._previous is not None and change(self._previous, flat).share >= NOISE:
            self._last_change = taken
        self._previous = flat


def _timed(stamped: Sequence[tuple[float, Any]], t0: float) -> list[Gesture]:
    """The gestures the event bus told of -- each from its intent and its end -- in seconds from the first picture.
    A gesture began its own length before it ended, and never before it was announced."""
    intents: dict[str, tuple[float, str, float]] = {}
    found: list[Gesture] = []
    for at, event in stamped:
        if not isinstance(event, dict) or event.get("type") != "agent":
            continue
        if event.get("phase") == "intent":
            gesture = event.get("gesture") or {}
            kind = str(gesture.get("kind", ""))
            if kind and kind not in UNTIMED:
                intents[str(event.get("id"))] = (at, kind, float(gesture.get("duration_ms") or 0) / 1000)
        elif event.get("phase") == "done" and str(event.get("id")) in intents:
            announced, kind, length = intents.pop(str(event.get("id")))
            found.append(Gesture(kind, max(announced, at - length) - t0, at - t0))
    return found
