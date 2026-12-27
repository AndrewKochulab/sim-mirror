# SPDX-License-Identifier: Apache-2.0
"""A step timeline: the app's log lines, its crash reports and a web console's lines, placed under the step that was
playing when each came, bounded, filtered, and said even when a source cannot be read."""

from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sim_mirror.core.timeline import (
    LINE_MAX,
    REPORT_WAIT_S,
    Asked,
    Event,
    WebConsole,
    app_of,
    asked,
    collect,
    render,
    timeline,
    when,
)
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.validation import Invalid

#: The moment the call began, on this Mac's clock.
START = datetime(2026, 12, 5, 10, 15, 0).timestamp()


def stamp(offset: float) -> str:
    return datetime.fromtimestamp(START + offset).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


class Log:
    def __init__(self, lines: list[str], failing: bool = False) -> None:
        self.lines = lines
        self.failing = failing
        self.asked: list[tuple[int, str | None]] = []

    async def logs(self, udid: str, *, since_s: int, bundle_id: str | None) -> list[str]:
        self.asked.append((since_s, bundle_id))
        if self.failing:
            raise DeviceControlError("log show failed")
        return self.lines


class Console:
    def __init__(self, failing: bool = False) -> None:
        self.failing = failing

    async def lines(self, since: float, until: float) -> list[tuple[float, str]]:
        if self.failing:
            raise RuntimeError("the inspector went away")
        return [(START + 1.5, "Uncaught TypeError: x is undefined")]


def device(kind: str = "simulator", launched: dict[str, int] | None = None, console: Any = None) -> Any:
    return SimpleNamespace(udid="u", kind=kind, launched=launched or {}, web_console=console)


def test_the_timeline_argument_is_off_on_or_what_it_asks_for() -> None:
    assert asked(None) is None and asked(False) is None
    assert asked(True) == Asked()
    assert asked({"bundle_id": "com.example.Notes", "filter": "error", "max_lines": 3}) == Asked(
        "com.example.Notes", "error", 3
    )
    for wrong, said in [
        ("yes", "timeline is true"),
        ({"lines": 3}, "timeline takes bundle_id, filter and max_lines, not lines"),
        ({"bundle_id": ""}, "timeline's bundle_id"),
        ({"filter": 3}, "timeline's filter"),
        ({"max_lines": 0}, "timeline's max_lines"),
    ]:
        with pytest.raises(Invalid, match=said):
            asked(wrong)


def test_a_lines_time_is_read_from_how_it_starts() -> None:
    assert when(f"{stamp(1.25)} E Notes[1:2] boom") == pytest.approx(START + 1.25)
    assert when(f"{stamp(0).replace(' ', 'T')} x") == pytest.approx(START)
    assert when("Dec  5 10:15:02 host x", now=START) == pytest.approx(START + 2)
    assert when("Dec  5 10:15:02 host x") is not None
    assert when("no time here") is None
    assert when("2026-13-45 10:15:02 x") is None


def test_the_app_is_the_one_asked_for_else_the_one_launched_last() -> None:
    assert app_of(device(launched={"a": 1, "b": 2}), Asked()) == "b"
    assert app_of(device(launched={"a": 1}), Asked("c")) == "c"
    assert app_of(device(), Asked()) is None


async def test_each_step_says_what_came_while_it_played_errors_first_and_crashes_whatever_the_filter(
    tmp_path: Path,
) -> None:
    report = tmp_path / "Notes.ips"
    report.write_text(
        json.dumps({"bundleID": "com.example.Notes", "platform": 7})
        + "\n"
        + json.dumps({"exception": {"type": "EXC_BREAKPOINT", "signal": "SIGTRAP"}})
    )
    os.utime(report, (START + 2.5, START + 2.5))
    log = Log(
        [
            f"{stamp(-10)} Df Notes[1:2] long before",
            "a line with no time",
            f"{stamp(0.1)} Df Notes[1:2] tapped",
            f"{stamp(1.2)} Df Notes[1:2] loading",
            f"{stamp(1.3)} E Notes[1:2] the request failed",
            f"{stamp(2.2)} Df Notes[1:2] (libswiftCore.dylib) Fatal error: crashing",
        ]
    )
    instance = device(launched={"com.example.Notes": 1}, console=Console())
    said = await timeline(
        instance, log, Asked(max_lines=2), START, [START, START + 1, START + 2],
        wall=lambda: START + 3, crash_folder=lambda: tmp_path,
    )  # fmt: skip
    assert log.asked == [(5, "com.example.Notes")]
    assert said == [
        "timeline: com.example.Notes's log, crash reports and web console, by step",
        "step 1: 1",
        f"  +100ms log: {stamp(0.1)} Df Notes[1:2] tapped",
        "step 2: 3",
        f"  +300ms log: {stamp(1.3)} E Notes[1:2] the request failed",
        "  +500ms console: Uncaught TypeError: x is undefined",
        "  … 1 more (filter or max_lines narrows them)",
        "step 3: 2",
        f"  +200ms crash: {stamp(2.2)} Df Notes[1:2] (libswiftCore.dylib) Fatal error: crashing",
        f"  +500ms crash: com.example.Notes crashed: EXC_BREAKPOINT (SIGTRAP) -- report {report}",
    ]
    filtered = await timeline(
        instance, log, Asked(filter="REQUEST"), START, [START, START + 2],
        wall=lambda: START + 3, crash_folder=lambda: tmp_path,
    )  # fmt: skip
    assert filtered[1:] == [
        "step 1: 1",
        f"  +1300ms log: {stamp(1.3)} E Notes[1:2] the request failed",
        "step 2: 2",
        f"  +200ms crash: {stamp(2.2)} Df Notes[1:2] (libswiftCore.dylib) Fatal error: crashing",
        f"  +500ms crash: com.example.Notes crashed: EXC_BREAKPOINT (SIGTRAP) -- report {report}",
    ]


async def test_a_crash_on_another_simulator_is_never_told(tmp_path: Path) -> None:
    mine, theirs = "4A2C1D52-9C1B-4E0E-8B53-0F6E3B1C7A11", "9F0B7C44-1D2E-4C5A-A6B7-2B7E5D3C1F22"
    for name, udid in (("mine", mine), ("theirs", theirs), ("unsaid", "")):
        ran = {"coalitionName": f"com.apple.CoreSimulator.SimDevice.{udid}"} if udid else {}
        report = tmp_path / f"{name}.ips"
        report.write_text(json.dumps({"bundleID": "com.example.Notes", "platform": 7}) + "\n" + json.dumps(ran))
        os.utime(report, (START + 1, START + 1))
    here = device()
    here.udid = mine
    for app, told in ((None, ["mine"]), ("com.example.Notes", ["mine", "unsaid"])):
        events, _ = await collect(
            here, Log([]), Asked(app), START, wall=lambda: START + 2, crash_folder=lambda: tmp_path
        )
        assert sorted(Path(event.text.rsplit(" ", 1)[1]).stem for event in events) == told


async def test_a_crash_whose_report_is_late_is_waited_for_and_said_when_it_never_comes(tmp_path: Path) -> None:
    log = Log([f"{stamp(0.5)} Df Notes[1:2] Terminating app due to uncaught exception"])
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)

    events, trouble = await collect(
        device(), log, Asked("com.example.Notes"), START, wall=lambda: START + 1, crash_folder=lambda: tmp_path,
        sleep=sleep,
    )  # fmt: skip
    assert [event.source for event in events] == ["crash"]
    assert sum(slept) == pytest.approx(REPORT_WAIT_S)
    assert trouble == [f"the log shows a crash whose report was not written within 6s: see {tmp_path}"]


async def test_what_cannot_be_read_is_said_after_the_steps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SIM_MIRROR_CRASH_REPORTS_DIR", str(tmp_path))
    said = await timeline(device(console=Console(failing=True)), Log([], failing=True), Asked(), START, [START])
    assert said == [
        "timeline: the device's errors and faults (no app launched here: bundle_id names one), crash reports and web"
        " console, by step",
        "step 1: nothing",
        "timeline: the log could not be read: log show failed",
        "timeline: the web console could not be read: the inspector went away",
    ]
    assert render([], [], Asked(), app=None, trouble=["x"])[1:] == ["timeline: x"]


async def test_an_android_apps_fatal_exception_is_a_crash_and_long_lines_are_cut() -> None:
    log = Log([f"{stamp(0.2)} 123 456 E AndroidRuntime: FATAL EXCEPTION: main " + "x" * 400])
    events, trouble = await collect(device("android"), log, Asked("com.example.notes"), START, wall=lambda: START + 1)
    assert [event.source for event in events] == ["crash"] and trouble == []
    system, _ = await collect(device("android"), log, Asked(), START, wall=lambda: START + 1)
    assert [event.source for event in system] == ["log"], "with no app named, another process's fatal line is a log"
    shown = render(events, [START], Asked(), app="com.example.notes")
    assert len(shown[2]) == len("  +200ms crash: ") + LINE_MAX and shown[2].endswith("…")
    assert isinstance(Console(), WebConsole)
    assert render([Event(START, "log", "x")], [START + 5], Asked(), app="a")[1:] == ["step 1: 1", "  +0ms log: x"]


async def test_the_reports_are_read_off_the_loop_every_agent_is_answered_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    read_on: list[int] = []

    def slow(*_args: object, **_options: object) -> list[object]:
        read_on.append(threading.get_ident())
        return []

    monkeypatch.setattr(sys.modules[collect.__module__], "new_reports", slow)
    await collect(device(), Log([]), Asked(None), START, wall=lambda: START + 1, crash_folder=lambda: tmp_path)
    assert read_on and threading.get_ident() not in read_on
