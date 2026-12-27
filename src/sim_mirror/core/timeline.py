# SPDX-License-Identifier: Apache-2.0
"""What the app did while each step of a call ran: its log lines, crash reports and web console lines, by time.

A step that answered ok can still have made the app log an error, throw in its web view or crash a moment later. With
``timeline`` on, `sim_act` and `sim_motion` answer each step with what came while it ran: from the step's start to the
next step's, the last until the call is answered. Each source is read once, after the steps, for the whole call:

* **the log**, through the device's own tool (`core.control.LogReader`): the app's lines -- the app named, else the one
  launched last here -- or the errors and faults when no app is known. Each line is placed by the time it starts with
  (`when`); a line of the app's that says it crashed -- a Swift fatal error, an uncaught exception, an Android app's
  fatal exception -- is marked a crash. With no app known, nothing is: every process's errors are there.
* **crash reports** a simulator's apps leave on this Mac (`platform.crash_reports`), placed by when they were written.
  The crash reporter writes one a few seconds after the app ends, so a timeline whose log shows a crash waits up to
  `REPORT_WAIT_S` for its report.
* **a web console**, where something reads one for the device (`WebConsole`): a seam, which a reader of a web view's
  inspector fills by setting ``DeviceInstance.web_console``. None does by default.

What is said is bounded -- `max_lines` lines a step, errors and faults first, each cut at `LINE_MAX` characters, the
rest counted -- and ``filter`` keeps only the lines that contain it, case ignored, and every crash. A source that
could not be read says so once, after the steps, rather than failing the call: the steps were played.
"""

from __future__ import annotations

import asyncio
import math
import os
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from sim_mirror.core.control import LogReader
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.platform.crash_reports import CrashReport, new_reports, reports_dir
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.validation import Invalid, whole

#: How many lines each step says by default, and the fewest and most a call may ask for.
MAX_LINES = 8
MAX_LINES_BOUNDS = (1, 50)
#: The longest a line is said, in characters.
LINE_MAX = 200
#: The longest filter.
FILTER_MAX = 200
#: How much earlier than the call's start the log is read from: a log's clock and this Mac's differ a little.
SLACK_S = 2.0
#: A log line's time where it starts: ``2026-12-05 10:15:02.123`` -- simctl's compact style, and logcat's with a year
#: -- or a syslog's ``Dec  5 10:15:02``.
_DATED = re.compile(r"\A(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?)")
_SYSLOG = re.compile(r"\A([A-Z][a-z]{2} +\d{1,2} \d{2}:\d{2}:\d{2})")
#: A log line marked an error or a fault: simctl's compact level after the time, logcat's after the pid and thread.
_SERIOUS = re.compile(r"\A\S+ \S+ (?:E|F|Error|Fault) |\A\S+ \S+ +\d+ +\d+ [EFW] ")
#: How an app's crash reads in its log: an Android app's, and a Swift or Objective-C app's on iOS.
_ANDROID_CRASH = re.compile(r"FATAL EXCEPTION|Fatal signal \d+")
_IOS_CRASH = re.compile(r"Fatal error: |Terminating app due to uncaught exception|EXC_BAD_ACCESS")
#: How long, at most, a timeline waits for the report of a crash its log shows: the crash reporter writes it a few
#: seconds after the app ends.
REPORT_WAIT_S = 6.0
REPORT_POLL_S = 0.5


@runtime_checkable
class WebConsole(Protocol):
    """A web view's console lines, where something reads them for a device."""

    async def lines(self, since: float, until: float) -> list[tuple[float, str]]:
        """The console's lines between two times on this Mac's clock (`time.time`), each with when it was written."""
        ...


@dataclass(frozen=True)
class Asked:
    """What a call asked its timeline for."""

    bundle_id: str | None = None
    filter: str | None = None
    max_lines: int = MAX_LINES


def asked(value: object) -> Asked | None:
    """A call's ``timeline`` argument: None for off, else what it asks for. Raises `Invalid` when it is wrong."""
    if value is None or value is False:
        return None
    if value is True:
        return Asked()
    if not isinstance(value, dict):
        raise Invalid("timeline is true, or {bundle_id, filter, max_lines}")
    unknown = set(value) - {"bundle_id", "filter", "max_lines"}
    if unknown:
        raise Invalid(f"timeline takes bundle_id, filter and max_lines, not {', '.join(sorted(unknown))}")
    bundle, wanted = value.get("bundle_id"), value.get("filter")
    if bundle is not None and (not isinstance(bundle, str) or not bundle or len(bundle) > 255):
        raise Invalid("timeline's bundle_id is an app's id, like com.example.Notes")
    if wanted is not None and (not isinstance(wanted, str) or not wanted or len(wanted) > FILTER_MAX):
        raise Invalid(f"timeline's filter is text of 1 to {FILTER_MAX} characters")
    lines = whole(value.get("max_lines"), MAX_LINES, MAX_LINES_BOUNDS, "timeline's max_lines", None)
    return Asked(bundle, wanted, lines)


@dataclass(frozen=True)
class Event:
    """One thing that came while a step ran: when, on this Mac's clock, where from, and what it said."""

    at: float
    source: str
    text: str


def when(line: str, *, now: float | None = None) -> float | None:
    """When a log line was written, on this Mac's clock, from the time it starts with -- local time, as simctl, logcat
    and a syslog print it; None when it starts with none."""
    dated = _DATED.match(line)
    try:
        if dated:
            return datetime.fromisoformat(dated[1].replace("T", " ")).timestamp()
        syslog = _SYSLOG.match(line)
        if syslog:
            year = datetime.fromtimestamp(now if now is not None else time.time()).year
            return datetime.strptime(f"{year} {syslog[1]}", "%Y %b %d %H:%M:%S").timestamp()
    except ValueError:
        return None
    return None


def app_of(instance: DeviceInstance, asked_for: Asked) -> str | None:
    """The app whose lines a timeline reads: the one asked for, else the one launched last on the device here."""
    if asked_for.bundle_id is not None:
        return asked_for.bundle_id
    return next(reversed(instance.launched), None) if instance.launched else None


async def collect(
    instance: DeviceInstance,
    control: LogReader,
    asked_for: Asked,
    started: float,
    *,
    wall: Callable[[], float] = time.time,
    crash_folder: Callable[[], Any] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> tuple[list[Event], list[str]]:
    """What came since `started`, on this Mac's clock, from every source this device has: the events, by time, and what
    could not be read."""
    now = wall()
    app = app_of(instance, asked_for)
    events: list[Event] = []
    trouble: list[str] = []
    since_s = max(1, math.ceil(now - started + SLACK_S))
    try:
        lines = await control.logs(instance.udid, since_s=since_s, bundle_id=app)
    except DeviceControlError as exc:
        trouble.append(f"the log could not be read: {exc}")
        lines = []
    crashes = _ANDROID_CRASH if instance.kind == "android" else _IOS_CRASH
    logged_crash = False
    for line in lines:
        at = when(line, now=now)
        if at is None or at < started - SLACK_S:
            continue
        # Only an app's own lines say it crashed: with none named, the log is every process's errors, and a system
        # daemon's "Fatal error" is one of them, not the app's crash.
        crashed = app is not None and crashes.search(line) is not None
        logged_crash = logged_crash or crashed
        events.append(Event(at, "crash" if crashed else "log", line))
    if instance.kind == "simulator":
        folder = crash_folder() if crash_folder is not None else reports_dir(os.environ)

        def written() -> list[CrashReport]:
            # An app this device launched may be told of by a report that does not say where it ran; no other is.
            return new_reports(folder, started - SLACK_S, app, udid=instance.udid, unsaid=app is not None)

        reports = await asyncio.to_thread(written)
        waited = 0.0
        while logged_crash and not reports and waited < REPORT_WAIT_S:
            await sleep(REPORT_POLL_S)
            waited += REPORT_POLL_S
            reports = await asyncio.to_thread(written)
        if logged_crash and not reports:
            trouble.append(
                f"the log shows a crash whose report was not written within {REPORT_WAIT_S:g}s: see {folder}"
            )
        events += [
            Event(report.at, "crash", f"{report.app} crashed: {report.ended} -- report {report.path}")
            for report in reports
        ]
    console: object = getattr(instance, "web_console", None)
    if isinstance(console, WebConsole):
        try:
            events += [Event(at, "console", said) for at, said in await console.lines(started - SLACK_S, now)]
        except Exception as exc:
            trouble.append(f"the web console could not be read: {exc}")
    events.sort(key=lambda event: event.at)
    return events, trouble


def _severity(event: Event) -> int:
    """0 for what says something went wrong -- a crash, a console line, a log line marked an error or a fault (simctl's
    ``E`` and ``F``, logcat's ``E``, ``F`` and ``W``) -- else 1."""
    if event.source != "log" or _SERIOUS.search(event.text):
        return 0
    return 1


def render(
    events: Sequence[Event],
    starts: Sequence[float],
    asked_for: Asked,
    *,
    app: str | None,
    trouble: Sequence[str] = (),
) -> list[str]:
    """The timeline's lines: under a heading, each step's events -- from its start to the next step's, the last to the
    end -- as ``  +ms source: text``, the step's start as zero, bounded and filtered."""
    wanted = asked_for.filter.casefold() if asked_for.filter else None
    kept = [event for event in events if wanted is None or event.source == "crash" or wanted in event.text.casefold()]
    whose = f"{app}'s log" if app else "the device's errors and faults (no app launched here: bundle_id names one)"
    lines = [f"timeline: {whose}, crash reports and web console, by step"]
    if not starts:
        return [*lines, *(f"timeline: {said}" for said in trouble)]
    for number, start in enumerate(starts, start=1):
        end = starts[number] if number < len(starts) else math.inf
        # What came before the first step is the first step's: its start and the call's are a moment apart.
        mine = [event for event in kept if (number == 1 or event.at >= start) and event.at < end]
        if not mine:
            lines.append(f"step {number}: nothing")
            continue
        lines.append(f"step {number}: {len(mine)}")
        # The errors first, then what came first: a step that logged hundreds of lines and one fault says the fault.
        shown = sorted(sorted(mine, key=_severity)[: asked_for.max_lines], key=lambda event: event.at)
        for event in shown:
            said = " ".join(event.text.split())
            said = said if len(said) <= LINE_MAX else said[: LINE_MAX - 1] + "…"
            lines.append(f"  +{max(0, round((event.at - start) * 1000))}ms {event.source}: {said}")
        if len(mine) > asked_for.max_lines:
            lines.append(f"  … {len(mine) - asked_for.max_lines} more (filter or max_lines narrows them)")
    lines += [f"timeline: {said}" for said in trouble]
    return lines


async def timeline(
    instance: DeviceInstance,
    control: LogReader,
    asked_for: Asked,
    started: float,
    starts: Sequence[float],
    *,
    wall: Callable[[], float] = time.time,
    crash_folder: Callable[[], Any] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> list[str]:
    """`collect`, then `render`: what a call's answer adds under its steps."""
    events, trouble = await collect(
        instance, control, asked_for, started, wall=wall, crash_folder=crash_folder, sleep=sleep
    )
    return render(events, starts, asked_for, app=app_of(instance, asked_for), trouble=trouble)
