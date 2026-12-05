# SPDX-License-Identifier: Apache-2.0
"""The app's own frame timings over one motion capture, from every source that knows them
(`perception.motion.timings`).

* **Android**: the app's statistics are cleared as the capture begins and read once it has settled, through the
  device's control (`AndroidControl.frame_stats`) -- the app the agent named, else the one in front.
* **A host**: its `seams.FrameTimingSource`, asked to begin and to end at the same moments.
* **A web view's page**, when the agent asks (``web_timings``): `web.frames.WebFrameTimings`, a source like a host's
  that measures inside the page through its inspector.

A source that cannot be read is said in the answer -- a note on its timings -- and never fails the capture, which has
its pictures either way. Times a host gives from when it began are moved to the first picture's clock.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol, runtime_checkable

from sim_mirror.connectors.base import ConnectorError
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.perception.motion.timings import FrameTimings, read, shifted
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.seams import FrameTimingSource

ANDROID = "android-gfxinfo"
#: What reading a source may raise that is reported rather than failing the capture.
_TROUBLE = (ConnectorError, DeviceControlError, OSError, ValueError)


@runtime_checkable
class FrameStats(Protocol):
    """A device control that reads an app's frame statistics: Android's."""

    async def foreground_app(self, udid: str) -> str | None: ...

    async def reset_frame_stats(self, udid: str, package: str) -> None: ...

    async def frame_stats(self, udid: str, package: str) -> FrameTimings: ...


class Timing:
    """One capture's frame timings: `begin` as it starts, `end` once it settles."""

    def __init__(
        self,
        instance: DeviceInstance,
        *,
        control: object,
        host: FrameTimingSource | None = None,
        app: str | None = None,
        clock: Callable[[], float] = time.monotonic,
        web: FrameTimingSource | None = None,
    ) -> None:
        self._instance = instance
        self._control = control if isinstance(control, FrameStats) and instance.kind == "android" else None
        #: The sources asked to begin and end, by the name their failures are said under.
        self._sources = [(name, source) for name, source in (("host", host), ("web", web)) if source is not None]
        self._app = app
        self._clock = clock
        self._package: str | None = None
        #: When each source that began did, on the capture's clock.
        self._began: dict[str, float] = {}
        #: Sources that could not begin, said as timings with a note.
        self._troubles: list[FrameTimings] = []

    async def begin(self) -> None:
        if self._control is not None:
            try:
                self._package = self._app or await self._control.foreground_app(self._instance.udid)
                if self._package is None:
                    self._troubles.append(FrameTimings(ANDROID, note="no app is in front to measure", measured=False))
                else:
                    await self._control.reset_frame_stats(self._instance.udid, self._package)
            except _TROUBLE as exc:
                self._package = None
                self._troubles.append(
                    FrameTimings(ANDROID, app=self._app or "", note=f"could not be cleared: {exc}", measured=False)
                )
        for name, source in self._sources:
            try:
                await source.begin(self._instance, self._app)
                self._began[name] = self._clock()
            except Exception as exc:
                self._troubles.append(FrameTimings(name, note=f"could not begin: {exc}", measured=False))

    async def end(self, first_picture: float | None = None) -> list[FrameTimings]:
        """Every source's timings; `first_picture` is the first picture's time on the capture's clock, so a host's
        times can be moved onto it."""
        found = list(self._troubles)
        if self._control is not None and self._package is not None:
            try:
                found.append(await self._control.frame_stats(self._instance.udid, self._package))
            except _TROUBLE as exc:
                found.append(FrameTimings(ANDROID, app=self._package, note=f"could not be read: {exc}", measured=False))
        for name, source in self._sources:
            began = self._began.get(name)
            if began is None:
                continue
            try:
                said = await source.end(self._instance, self._app)
                if said is not None:
                    timings = read(said, source=name)
                    offset = began - first_picture if first_picture is not None else 0.0
                    found.append(shifted(timings, offset))
            except Exception as exc:
                found.append(FrameTimings(name, note=f"could not be read: {exc}", measured=False))
        return found
