# SPDX-License-Identifier: Apache-2.0
"""What simctl and a simulator's data folder say of a device's state: its status bar's overrides, the apps running,
its own defaults, the permissions it keeps, and the crash reports its apps leave on the Mac."""

from __future__ import annotations

import contextlib
import json
import os
import plistlib
import sqlite3
from pathlib import Path

import pytest

from sim_mirror.platform.crash_reports import CRASH_REPORTS_DIR_ENV, REPORTS_MAX, new_reports, reports_dir
from sim_mirror.platform.device_data import LOCATION_CLIENTS, PERMISSIONS_MAX, Permission, permissions
from sim_mirror.platform.simctl import Simctl, SimctlError
from sim_mirror.testing.fakes import BOOTED_UDID, FakeXcrun

UDID = BOOTED_UDID


async def test_the_status_bar_overrides_are_read_without_their_heading() -> None:
    fake = FakeXcrun().on(
        "simctl", "status_bar", UDID, "list",
        out="Current Status Bar Overrides:\n=============================\nTime: 09:41\nBattery Level: 100\n",
    )  # fmt: skip
    assert await Simctl(fake).status_bar_overrides(UDID) == ["Time: 09:41", "Battery Level: 100"]
    plain = FakeXcrun().on("simctl", "status_bar", out="Current Status Bar Overrides:\n===\n")
    assert await Simctl(plain).status_bar_overrides(UDID) == []


async def test_the_apps_running_are_read_from_the_devices_launchd() -> None:
    listed = (
        "PID\tStatus\tLabel\n"
        "5483\t0\tUIKitApplication:com.apple.Preferences[2f1a][rb-legacy]\n"
        "-\t0\tUIKitApplication:com.example.Gone[aa]\n"
        "771\t0\tcom.apple.backboardd\n"
        "812\t0\tUIKitApplication:com.example.Notes[9c3e][rb-legacy]\n"
    )
    fake = FakeXcrun().on("simctl", "spawn", UDID, "launchctl", "list", out=listed)
    assert await Simctl(fake).running_apps(UDID) == {5483: "com.apple.Preferences", 812: "com.example.Notes"}


async def test_a_default_is_read_and_one_not_set_is_none() -> None:
    fake = FakeXcrun().on("simctl", "spawn", UDID, "defaults", "read", "com.apple.Accessibility", out="1\n")
    assert await Simctl(fake).default(UDID, "com.apple.Accessibility", "ReduceMotionEnabled") == "1"
    unset = FakeXcrun().on("simctl", "spawn", rc=1, err="does not exist")
    assert await Simctl(unset).default(UDID, "com.apple.Accessibility", "ReduceMotionEnabled") is None
    with pytest.raises(SimctlError, match="not a defaults domain"):
        await Simctl(FakeXcrun()).default(UDID, "com.apple.Accessibility; rm", "ReduceMotionEnabled")


def _tcc(data: Path, rows: list[tuple[str, str, int]]) -> None:
    folder = data / "Library" / "TCC"
    folder.mkdir(parents=True)
    with contextlib.closing(sqlite3.connect(folder / "TCC.db")) as db, db:
        db.execute("CREATE TABLE access (service TEXT, client TEXT, auth_value INTEGER)")
        db.executemany("INSERT INTO access VALUES (?, ?, ?)", rows)


def test_permissions_are_read_from_the_tcc_database_and_locationd_for_the_apps_asked(tmp_path: Path) -> None:
    _tcc(
        tmp_path,
        [
            ("kTCCServiceCamera", "com.example.Notes", 0),
            ("kTCCServicePhotos", "com.example.Notes", 2),
            ("kTCCServicePhotos", "com.example.Other", 2),
            ("kTCCServiceUnknown", "com.example.Notes", 2),
            ("kTCCServiceCamera", "com.example.Notes", 5),
        ],
    )
    clients = tmp_path / LOCATION_CLIENTS
    clients.parent.mkdir(parents=True)
    clients.write_bytes(plistlib.dumps({"icom.example.Notes:": {"Authorization": 4}, "icom.example.Other:": "x"}))
    assert permissions(tmp_path, ["com.example.Notes"]) == [
        Permission("com.example.Notes", "camera", "denied"),
        Permission("com.example.Notes", "location", "granted always"),
        Permission("com.example.Notes", "photos", "granted"),
    ]
    assert permissions(tmp_path, []) == []
    assert permissions(tmp_path, ["com.example.Other"]) == [Permission("com.example.Other", "photos", "granted")]


def test_permissions_that_cannot_be_read_say_nothing(tmp_path: Path) -> None:
    assert permissions(tmp_path, ["com.example.Notes"]) == []
    (tmp_path / "Library" / "TCC").mkdir(parents=True)
    (tmp_path / "Library" / "TCC" / "TCC.db").write_bytes(b"not a database")
    clients = tmp_path / LOCATION_CLIENTS
    clients.parent.mkdir(parents=True)
    clients.write_bytes(b"not a plist")
    assert permissions(tmp_path, ["com.example.Notes"]) == []


def test_permissions_are_capped(tmp_path: Path) -> None:
    apps = [f"com.example.App{n:03}" for n in range(PERMISSIONS_MAX + 5)]
    _tcc(tmp_path, [("kTCCServiceCamera", app, 2) for app in apps])
    assert len(permissions(tmp_path, apps)) == PERMISSIONS_MAX


def _report(folder: Path, name: str, header: dict[str, object], body: str, at: float) -> Path:
    path = folder / name
    path.write_text(json.dumps(header) + "\n" + body)
    os.utime(path, (at, at))
    return path


def test_new_crash_reports_are_the_simulated_apps_since_a_moment_oldest_first(tmp_path: Path) -> None:
    app = "com.example.Notes"
    body = json.dumps({"exception": {"type": "EXC_CRASH", "signal": "SIGABRT"}})
    late = _report(tmp_path, "Notes-2.ips", {"bundleID": app, "platform": 7}, body, 2_000)
    early = _report(tmp_path, "Notes-1.ips", {"bundleID": app, "platform": 7}, "{}", 1_500)
    _report(tmp_path, "Old.ips", {"bundleID": app, "platform": 7}, body, 500)
    _report(tmp_path, "Mac.ips", {"bundleID": "com.example.MacApp", "platform": 1}, body, 1_800)
    system = _report(tmp_path, "Daemon.ips", {"app_name": "daemon", "is_simulated": 1}, "not json", 1_900)
    (tmp_path / "Broken.ips").write_text("not json\n")
    (tmp_path / "Odd.ips").write_text("[]\n")
    os.utime(tmp_path / "Broken.ips", (1_900, 1_900))
    os.utime(tmp_path / "Odd.ips", (1_900, 1_900))
    found = new_reports(tmp_path, 1_000, app)
    assert [(report.path, report.ended, report.at) for report in found] == [
        (early, "a crash", 1_500),
        (late, "EXC_CRASH (SIGABRT)", 2_000),
    ]
    everyone = new_reports(tmp_path, 1_000, None)
    assert [report.path for report in everyone] == [early, system, late]
    assert everyone[1].ended == "a crash" and everyone[1].app == "daemon"
    assert new_reports(tmp_path / "missing", 0, None) == []


def test_the_reports_of_one_simulator_are_those_that_say_so(tmp_path: Path) -> None:
    mine, theirs = "4A2C1D52-9C1B-4E0E-8B53-0F6E3B1C7A11", "9F0B7C44-1D2E-4C5A-A6B7-2B7E5D3C1F22"
    head: dict[str, object] = {"bundleID": "com.example.Notes", "platform": 7}
    group = '"coalitionName" : "com.apple.CoreSimulator.SimDevice.%s"'
    ran = r'"procPath" : "\/Users\/USER\/Library\/Developer\/CoreSimulator\/Devices\/%s\/data\/Containers\/N"'
    by_group = _report(tmp_path, "a.ips", head, "{" + group % mine + "}", 1_000)
    by_path = _report(tmp_path, "b.ips", head, "{" + ran % mine.lower() + "}", 1_001)
    _report(tmp_path, "c.ips", head, "{" + group % theirs + ", " + ran % mine + "}", 1_002)
    unsaid = _report(tmp_path, "d.ips", head, json.dumps({"note": group % mine}), 1_003)
    found = [report.path for report in new_reports(tmp_path, 0, None, udid=mine)]
    assert found == [by_group, by_path], "what an app wrote into its report names no simulator"
    assert [report.path for report in new_reports(tmp_path, 0, None, udid=mine, unsaid=True)] == [*found, unsaid]


def test_a_report_that_cannot_be_opened_is_left_out(tmp_path: Path) -> None:
    path = _report(tmp_path, "Notes.ips", {"bundleID": "a", "platform": 7}, "{}", 2_000)
    path.chmod(0)
    try:
        assert new_reports(tmp_path, 0, None) == []
    finally:
        path.chmod(0o600)


def test_the_reports_folder_is_the_macs_own_unless_moved(tmp_path: Path) -> None:
    assert reports_dir({}, tmp_path) == tmp_path / "Library" / "Logs" / "DiagnosticReports"
    assert reports_dir({CRASH_REPORTS_DIR_ENV: str(tmp_path / "x")}) == tmp_path / "x"
    assert reports_dir({}).name == "DiagnosticReports"


def test_a_reports_folder_that_cannot_be_read_has_no_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unreadable(self: Path, pattern: str) -> list[Path]:
        raise PermissionError(13, "Operation not permitted")

    monkeypatch.setattr(Path, "glob", unreadable)
    assert new_reports(tmp_path, 0, None) == []


def test_the_crashes_of_other_simulators_do_not_hide_an_older_one_of_this(tmp_path: Path) -> None:
    mine, theirs = "4A2C1D52-9C1B-4E0E-8B53-0F6E3B1C7A11", "9F0B7C44-1D2E-4C5A-A6B7-2B7E5D3C1F22"
    head: dict[str, object] = {"bundleID": "com.example.Notes", "platform": 7}

    def ran(udid: str) -> str:
        return json.dumps({"coalitionName": f"com.apple.CoreSimulator.SimDevice.{udid}"})

    first, second = (_report(tmp_path, f"mine-{at}.ips", head, ran(mine), at) for at in (1_000, 1_001))
    for index in range(3 * REPORTS_MAX):
        _report(tmp_path, f"theirs-{index}.ips", head, ran(theirs), 2_000 + index)
    assert [report.path for report in new_reports(tmp_path, 0, None, udid=mine)] == [first, second]
    assert [report.path for report in new_reports(tmp_path, 0, None, udid=mine, most=1)] == [second]
    assert len(new_reports(tmp_path, 0, None)) == REPORTS_MAX


def test_a_long_report_still_says_where_its_app_ran_and_how_it_ended(tmp_path: Path) -> None:
    mine = "4A2C1D52-9C1B-4E0E-8B53-0F6E3B1C7A11"
    head: dict[str, object] = {"bundleID": "com.example.Notes", "platform": 7}
    group = {"coalitionName": f"com.apple.CoreSimulator.SimDevice.{mine}", "exception": {"type": "EXC_CRASH"}}
    _report(tmp_path, "long.ips", head, json.dumps({"threads": "y" * 200_000, **group}), 1_000)
    copied = {"procPath": f"/Users/a/Library/Developer/XCTestDevices/{mine}/data/Containers/N"}
    _report(tmp_path, "copy.ips", head, json.dumps(copied), 1_001)
    _report(tmp_path, "deep.ips", head, "[" * 100_000, 1_002)
    found = new_reports(tmp_path, 0, None)
    assert [(report.udid, report.ended) for report in found] == [
        (mine, "EXC_CRASH"),
        (mine, "a crash"),
        ("", "a crash"),
    ]
