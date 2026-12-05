# SPDX-License-Identifier: Apache-2.0
"""One capture's frame timings: an Android app's statistics cleared and read, a host asked to begin and end, its
times moved onto the first picture's clock, and every source that could not be read said rather than failing."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sim_mirror.api import Scope
from sim_mirror.core.frame_timings import ANDROID, Timing
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.perception.motion.timings import FrameTimings
from sim_mirror.platform.errors import DeviceControlError

SCOPE = Scope(id="lab", group="tests", label="lab")


def device(kind: str = "android") -> DeviceInstance:
    return DeviceInstance(
        udid="avd-1",
        name="Pixel",
        runtime="Android 16",
        owner=SCOPE,
        developer_dir="",
        scopes={SCOPE.id},
        created=False,
        connector="adb",
        capabilities=frozenset(),
        kind=kind,  # type: ignore[arg-type]
    )


class Stats:
    def __init__(self, front: str | None = "com.example.lab", *, fail: str = "") -> None:
        self.front = front
        self.fail = fail
        self.calls: list[tuple[str, ...]] = []

    async def foreground_app(self, udid: str) -> str | None:
        self.calls.append(("front", udid))
        return self.front

    async def reset_frame_stats(self, udid: str, package: str) -> None:
        self.calls.append(("reset", package))
        if self.fail == "reset":
            raise DeviceControlError("adb went away")

    async def frame_stats(self, udid: str, package: str) -> FrameTimings:
        self.calls.append(("read", package))
        if self.fail == "read":
            raise OSError("socket closed")
        return FrameTimings(ANDROID, app=package, frames=10, janky=1)


class Host:
    def __init__(self, said: Mapping[str, Any] | None = None, *, fail: str = "") -> None:
        self.said = said
        self.fail = fail
        self.apps: list[str | None] = []

    async def begin(self, device: Any, app: str | None) -> None:
        self.apps.append(app)
        if self.fail == "begin":
            raise RuntimeError("no page")

    async def end(self, device: Any, app: str | None) -> Mapping[str, Any] | None:
        if self.fail == "end":
            raise RuntimeError("page closed")
        return self.said


def clock_at(*times: float) -> Any:
    it = iter(times)
    return lambda: next(it)


async def test_an_android_app_in_front_is_cleared_then_read() -> None:
    stats = Stats()
    timing = Timing(device(), control=stats)
    await timing.begin()
    found = await timing.end(1.0)
    assert stats.calls == [("front", "avd-1"), ("reset", "com.example.lab"), ("read", "com.example.lab")]
    assert [timings.jank_pct for timings in found] == [10.0]


async def test_the_app_named_is_measured_rather_than_the_one_in_front() -> None:
    stats = Stats()
    timing = Timing(device(), control=stats, app="org.named")
    await timing.begin()
    await timing.end()
    assert stats.calls == [("reset", "org.named"), ("read", "org.named")]


async def test_no_app_in_front_or_a_failure_is_said_and_never_fails_the_capture() -> None:
    nobody = Timing(device(), control=Stats(front=None))
    await nobody.begin()
    (said,) = await nobody.end()
    assert said.note == "no app is in front to measure" and not said.measured
    uncleared = Timing(device(), control=Stats(fail="reset"), app="org.a")
    await uncleared.begin()
    (said,) = await uncleared.end()
    assert said.note == "could not be cleared: adb went away" and said.app == "org.a"
    unread = Timing(device(), control=Stats(fail="read"))
    await unread.begin()
    (said,) = await unread.end()
    assert said.note == "could not be read: socket closed" and said.app == "com.example.lab"


async def test_a_simulator_or_a_control_without_statistics_has_no_android_source() -> None:
    simulator = Timing(device("simulator"), control=Stats())
    await simulator.begin()
    assert await simulator.end() == []
    plain = Timing(device(), control=object())
    await plain.begin()
    assert await plain.end() == []


async def test_a_host_s_times_are_moved_onto_the_first_picture_s_clock() -> None:
    host = Host({"source": "web", "long_tasks": [{"at_ms": 100, "ms": 80}]})
    timing = Timing(device("simulator"), control=None, host=host, app="page", clock=clock_at(10.0))
    await timing.begin()
    (said,) = await timing.end(10.25)
    assert host.apps == ["page"]
    assert said.source == "web" and said.long_tasks == ((-0.15, 80.0),)
    unmoved = Timing(device("simulator"), control=None, host=Host({"frames": 3}), clock=clock_at(4.0))
    await unmoved.begin()
    (said,) = await unmoved.end()
    assert said.frames == 3


async def test_a_host_that_says_nothing_cannot_begin_or_end_or_says_nonsense_is_reported() -> None:
    silent = Timing(device("simulator"), control=None, host=Host(None), clock=clock_at(0.0))
    await silent.begin()
    assert await silent.end(0.0) == []
    unbegun = Timing(device("simulator"), control=None, host=Host(fail="begin"))
    await unbegun.begin()
    (said,) = await unbegun.end(0.0)
    assert said.note == "could not begin: no page" and said.source == "host" and not said.measured
    unended = Timing(device("simulator"), control=None, host=Host(fail="end"), clock=clock_at(0.0))
    await unended.begin()
    (said,) = await unended.end(0.0)
    assert said.note == "could not be read: page closed"
    nonsense = Timing(device("simulator"), control=None, host=Host({"fps": 60}), clock=clock_at(0.0))
    await nonsense.begin()
    (said,) = await nonsense.end(0.0)
    assert said.note.startswith("could not be read: frame timings do not take fps")
