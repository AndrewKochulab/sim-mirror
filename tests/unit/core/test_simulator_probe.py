# SPDX-License-Identifier: Apache-2.0
"""A simulator's state as simctl and its data folder say it: what `sim_device state` reads beside the display."""

from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

from sim_mirror.core.control import INPUT_PATHS, ProbedState, SimulatorControl, StateProbe
from sim_mirror.platform.device_data import DEVICES_DIR_ENV, Permission
from sim_mirror.platform.simctl import Simctl
from sim_mirror.testing.fakes import BOOTED_UDID, FakeXcrun

UDID = BOOTED_UDID


async def test_probe_reads_the_status_bar_reduce_motion_the_apps_input_path_and_permissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DEVICES_DIR_ENV, str(tmp_path))
    location = tmp_path / UDID / "data" / "Library" / "Caches" / "locationd"
    location.mkdir(parents=True)

    location.joinpath("clients.plist").write_bytes(plistlib.dumps({"icom.example.Notes:": {"Authorization": 2}}))
    fake = (
        FakeXcrun()
        .on("simctl", "status_bar", UDID, "list", out="Current Status Bar Overrides:\n===\nTime: 09:41\n")
        .on("simctl", "spawn", UDID, "defaults", "read", out="1\n")
        .on(
            "simctl", "spawn", UDID, "launchctl", "list",
            out="1\t0\tUIKitApplication:com.apple.Preferences[1][rb-legacy]\n2\t0\tUIKitApplication:com.example.Notes[2]\n",
        )
        .on("simctl", "spawn", UDID, "launchctl", "print", out="\truns = 2\n")
    )  # fmt: skip
    control = SimulatorControl(Simctl(fake))
    assert isinstance(control, StateProbe)
    probed = await control.probe(UDID, ["com.example.Asked"])
    assert probed == ProbedState(
        status_bar="overridden: Time: 09:41",
        reduce_motion=True,
        running={1: "com.apple.Preferences", 2: "com.example.Notes"},
        permissions=(Permission("com.example.Notes", "location", "granted while in use"),),
        input_path=INPUT_PATHS[True],
    )


async def test_probe_of_a_plain_simulator_says_its_own_status_bar_and_nothing_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DEVICES_DIR_ENV, str(tmp_path))
    fake = (
        FakeXcrun()
        .on("simctl", "status_bar", out="")
        .on("simctl", "spawn", UDID, "defaults", rc=1)
        .on("simctl", "spawn", UDID, "launchctl", "list", out="")
        .on("simctl", "spawn", UDID, "launchctl", "print", rc=113)
    )
    probed = await SimulatorControl(Simctl(fake)).probe(UDID, [])
    assert (probed.status_bar, probed.reduce_motion, probed.running, probed.input_path) == (
        "the device's own",
        None,
        {},
        None,
    )
