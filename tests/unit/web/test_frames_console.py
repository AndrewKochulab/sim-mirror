# SPDX-License-Identifier: Apache-2.0
"""A web view's page as a frame timing source (`web.frames`) and its console as a step timeline reads it
(`web.console`), against canned web content."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from sim_mirror.core.frame_timings import Timing
from sim_mirror.perception.motion.timings import read
from sim_mirror.testing.web import CannedWeb
from sim_mirror.web import frames
from sim_mirror.web.console import WatchedConsole, watch_console, watched
from sim_mirror.web.frames import WebFrameTimings, janky, timings
from sim_mirror.web.page import ConsoleMessage, PageInfo, WebInspectorError

FRONT = PageInfo("PID:34/1", "Shop", "com.example.shop", 34, "Cart", "about:blank", True)


def device(kind: str = "simulator", udid: str = "SIM") -> Any:
    return SimpleNamespace(udid=udid, kind=kind, developer_dir="/Xcode", web_console=None)


def test_a_frame_is_janky_when_longer_than_one_and_a_half_of_the_page_s_own_interval() -> None:
    assert janky([]) == 0
    assert janky([16.7] * 18 + [24.0, 40.0]) == 1
    assert janky([8.3] * 18 + [13.0, 20.0]) == 2
    # A page under 120 a second is held to no faster than that.
    assert janky([1.0] * 9 + [13.0]) == 1


def test_what_webkit_does_not_report_is_said_and_never_taken_for_none() -> None:
    said = timings({"frames": [16.7, 16.6, 50.0, -1, "x"], "kinds": ["mark", "measure"]}, "com.example.shop")
    assert said["frames"] == 3 and said["janky_frames"] == 1 and said["unmeasured"] == ["long_tasks", "layout_shifts"]
    assert "no long tasks or layout shifts" in said["note"] and "longtask or layout-shift" in said["note"]
    parsed = read(said)
    assert parsed.source == "web" and not parsed.sees("long_tasks") and parsed.frames == 3


def test_an_engine_that_reports_both_gives_them_and_drops_what_is_not_an_entry() -> None:
    said = timings(
        {
            "frames": [16.7, 16.7],
            "kinds": ["longtask", "layout-shift"],
            "long_tasks": [{"at_ms": 10, "ms": 80}, {"at_ms": -1, "ms": 5}, "x"],
            "layout_shifts": [{"at_ms": 20, "score": 0.12}, {"at_ms": 30}],
        },
        "page",
    )
    assert said["note"] == "" and said["unmeasured"] == []
    assert said["long_tasks"] == [{"at_ms": 10.0, "ms": 80.0}] and said["layout_shifts"] == [
        {"at_ms": 20.0, "score": 0.12}
    ]
    hidden = timings({"kinds": ["longtask", "layout-shift"]}, "page")
    assert hidden["note"] == "the page drew no frame while measured: it may be hidden" and hidden["frames"] == 0
    both = timings({}, "page")
    assert both["note"].startswith("the page drew no frame while measured: it may be hidden; this page's engine")


async def test_measuring_begins_and_ends_on_the_same_page_and_says_its_app() -> None:
    web = CannedWeb([FRONT], {"frames_begin": {"kinds": []}, "frames_end": {"frames": [16.7, 16.7], "kinds": []}})
    source = WebFrameTimings(web)
    assert await source.end(device(), None) is None
    await source.begin(device(), None)
    assert source.measuring == {"SIM": ("PID:34/1", "com.example.shop")}
    said = await source.end(device(), None)
    assert said is not None and said["app"] == "com.example.shop" and said["frames"] == 2
    assert [name for name, _ in web.ran] == ["frames_begin", "frames_end"] and web.ran[0][1] == {"max": frames.KEPT_MAX}
    assert web.closed == 2 and source.measuring == {}


async def test_a_page_loaded_again_while_measured_and_a_device_with_no_web_content_are_refused() -> None:
    web = CannedWeb([FRONT], {"frames_end": {"missing": True}})
    source = WebFrameTimings(web)
    await source.begin(device(), None)
    with pytest.raises(WebInspectorError, match="loaded again or left"):
        await source.end(device(), None)
    with pytest.raises(WebInspectorError):
        await source.begin(device("macos"), None)
    with pytest.raises(WebInspectorError, match="a tvos device's web content is not read"):
        await source.begin(device("tvos"), None)


async def test_a_capture_asked_for_web_timings_gives_them_shifted_and_says_when_it_could_not() -> None:
    web = CannedWeb([FRONT], {"frames_begin": {"kinds": []}, "frames_end": {"frames": [16.7], "kinds": []}})
    now = [10.0]
    instance: Any = SimpleNamespace(udid="SIM", kind="simulator", developer_dir="/Xcode", web_console=None)
    timing = Timing(instance, control=None, web=WebFrameTimings(web), clock=lambda: now[0])
    await timing.begin()
    found = await timing.end(9.5)
    assert [t.source for t in found] == ["web"] and found[0].unmeasured == {"long_tasks", "layout_shifts"}
    gone = Timing(instance, control=None, web=WebFrameTimings(CannedWeb([])), clock=lambda: now[0])
    await gone.begin()
    said = await gone.end(9.5)
    assert said[0].source == "web" and not said[0].measured and said[0].note.startswith("could not begin")
    broken = CannedWeb([FRONT], {"frames_begin": {}, "frames_end": WebInspectorError("the page went away")})
    failing = Timing(instance, control=None, web=WebFrameTimings(broken), clock=lambda: now[0])
    await failing.begin()
    assert (await failing.end(None))[0].note == "could not be read: the page went away"


async def test_the_console_of_a_watched_page_is_read_between_two_times_by_when_each_message_was() -> None:
    web = CannedWeb([FRONT])
    instance: Any = device()
    assert await watch_console(None, instance) == "no web content is read on this device"
    assert await watch_console(web, device("macos")) == "no web content is read on this device"
    assert await watch_console(CannedWeb([]), instance) is not None and instance.web_console is None
    assert await WatchedConsole(web, "SIM").lines(0, 2000) == []
    web.messages = [
        ConsoleMessage("log", "early", 900.0),
        ConsoleMessage("error", "in time", 1001.0),
        ConsoleMessage("warn", "heard", heard=1002.0),
        ConsoleMessage("log", "never placed"),
    ]
    assert await watch_console(web, instance) is None
    console = instance.web_console
    assert isinstance(console, WatchedConsole)
    assert await console.lines(1000.0, 1005.0) == [(1001.0, "error: in time"), (1002.0, "warn: heard")]
    # A second call keeps the watch and the console it set.
    assert await watch_console(web, instance) is None and instance.web_console is console
    watched(CannedWeb([FRONT]), instance)
    assert instance.web_console is not console


def test_a_message_is_placed_by_the_inspector_s_time_else_by_when_it_was_heard() -> None:
    assert ConsoleMessage("log", "a", 5.0, heard=9.0).when == 5.0
    assert ConsoleMessage("log", "a", heard=9.0).when == 9.0
    assert ConsoleMessage("log", "a").when is None
    assert ConsoleMessage("log", "a", 5.0, heard=1.0) == ConsoleMessage("log", "a", 5.0, heard=2.0)
