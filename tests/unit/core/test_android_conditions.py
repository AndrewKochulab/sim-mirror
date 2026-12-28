# SPDX-License-Identifier: Apache-2.0
"""What a walkthrough may need of an Android device: the commands, and the scripts that set an app's data aside, run
here in a shell of this computer, in a folder that stands for the app's."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sim_mirror.connectors.base import Capability
from sim_mirror.core import android_conditions as android
from sim_mirror.core.android_conditions import AndroidConditions
from sim_mirror.core.android_control import AndroidControl
from sim_mirror.core.conditions import ConditionRefused, DeviceConditions, Lost
from sim_mirror.core.device_changes import DeviceChanges
from sim_mirror.flows.model import Needs
from sim_mirror.platform.adb import Adb, AdbError
from sim_mirror.testing.adb import FakeAdbServer

APP = "com.example.notes"
UDID = "avd-Pixel-9-0a1b2c"
SERIAL = "emulator-5554"
PACKAGE = f"""Packages:
  Package [{APP}] (1a2b3c):
    install permissions:
      android.permission.INTERNET: granted=true
    User 0: ceDataInode=1 installed=true
      runtime permissions:
        android.permission.POST_NOTIFICATIONS: granted=false, flags=[ USER_SENSITIVE_WHEN_GRANTED]
        android.permission.CAMERA: granted=true, flags=[ USER_SET|USER_SENSITIVE_WHEN_GRANTED]
        android.permission.READ_CONTACTS: granted=false, flags=[ USER_SET|USER_FIXED]
        android.permission.RECORD_AUDIO: granted=true, flags=[ SYSTEM_FIXED]
        com.example.permission.OWN: granted=true
      disabledComponents:
    User 10: ceDataInode=2 installed=true
      runtime permissions:
        android.permission.CAMERA: granted=false
"""


@pytest.fixture
async def server() -> AsyncIterator[FakeAdbServer]:
    async with FakeAdbServer() as fake:
        fake.emulator()
        fake.on(f"dumpsys package {APP}", out=PACKAGE)
        for quiet in ("pm ", "cmd locale set", "content call", "rm -rf"):
            fake.on(quiet)
        yield fake


def tool(server: FakeAdbServer) -> AndroidConditions:
    async def serial_of(udid: str) -> str:
        assert udid == UDID
        return SERIAL

    return AndroidConditions(Adb(server.address), serial_of)


# -- what an app may use -----------------------------------------------------------------------------------------------


async def test_a_permission_is_answered_so_that_nobody_is_asked_and_put_back_as_it_was(server: FakeAdbServer) -> None:
    conditions = tool(server)
    wanted = {"notifications": "allow", "camera": "refuse", "contacts": "allow"}
    was = await conditions.permissions_was(UDID, APP, wanted, clean=False)
    name = "android.permission."
    assert was == {
        f"{name}POST_NOTIFICATIONS": [False],
        f"{name}CAMERA": [True, "USER_SET"],
        f"{name}READ_CONTACTS": [False, "USER_SET", "USER_FIXED"],
    }
    server.calls.clear()
    await conditions.set_permissions(UDID, APP, wanted, was)
    set_flags, clear = f"pm set-permission-flags {APP} {name}", f"pm clear-permission-flags {APP} {name}"
    assert server.commands() == [
        f"pm revoke {APP} {name}CAMERA",
        f"{clear}CAMERA user-set",
        f"{clear}READ_CONTACTS user-set user-fixed",
        f"pm grant {APP} {name}POST_NOTIFICATIONS",
        f"{set_flags}POST_NOTIFICATIONS user-set",
        f"pm revoke {APP} {name}CAMERA",
        f"{set_flags}CAMERA user-set user-fixed",
        f"pm grant {APP} {name}READ_CONTACTS",
        f"{set_flags}READ_CONTACTS user-set",
    ]
    server.calls.clear()
    await conditions.permissions_back(UDID, APP, was)
    assert server.commands() == [
        f"pm revoke {APP} {name}POST_NOTIFICATIONS",
        f"{clear}POST_NOTIFICATIONS user-set user-fixed",
        f"pm grant {APP} {name}CAMERA",
        f"{clear}CAMERA user-fixed",
        f"{set_flags}CAMERA user-set",
        f"pm revoke {APP} {name}READ_CONTACTS",
        f"{set_flags}READ_CONTACTS user-set user-fixed",
    ]


async def test_a_clean_app_is_asked_everything_again_but_what_the_device_fixed(server: FakeAdbServer) -> None:
    was = await tool(server).permissions_was(UDID, APP, {}, clean=True)
    assert [name.rsplit(".", 1)[1] for name in was] == ["POST_NOTIFICATIONS", "CAMERA", "READ_CONTACTS", "OWN"]


async def test_what_cannot_be_answered_says_why(server: FakeAdbServer) -> None:
    conditions = tool(server)
    with pytest.raises(ConditionRefused, match="“siri” is not one of calendar, camera"):
        conditions.service("siri")
    with pytest.raises(ConditionRefused, match="never asks for calendar"):
        await conditions.permissions_was(UDID, APP, {"calendar": "allow"}, clean=False)
    with pytest.raises(ConditionRefused, match="RECORD_AUDIO is fixed by the device"):
        await conditions.permissions_was(UDID, APP, {"microphone": "refuse"}, clean=False)
    once = PACKAGE.replace("[ USER_SET|USER_SENSITIVE_WHEN_GRANTED]", "[ USER_SET|ONE_TIME]")
    server.on(f"dumpsys package {APP}", out=once)
    server.calls.clear()
    for wanted, clean in (({"camera": "refuse"}, False), ({}, True)):
        with pytest.raises(ConditionRefused, match="CAMERA was allowed only this time, which no tool could give back"):
            await conditions.permissions_was(UDID, APP, wanted, clean=clean)
    assert all(command.startswith("dumpsys ") for command in server.commands()), "nothing was changed"
    with pytest.raises(ConditionRefused, match="push message"):
        await conditions.push(UDID, APP, b"{}")
    server.on(f"dumpsys package {APP}", out="Unable to find package\n")
    with pytest.raises(ConditionRefused, match="or is not installed"):
        await conditions.permissions_was(UDID, APP, {"camera": "allow"}, clean=False)


# -- its language and pictures -----------------------------------------------------------------------------------------


async def test_the_app_is_given_a_language_and_gets_its_own_back(server: FakeAdbServer) -> None:
    conditions = tool(server)
    server.on("cmd locale get-app-locales", out=f"Locales for {APP} for user 0 are [pt-BR,en-US]\n")
    assert await conditions.locale_was(UDID, APP) == "pt-BR,en-US"
    assert await conditions.region_language(UDID, APP) == "pt"
    server.calls.clear()
    await conditions.set_locale(UDID, APP, "zh-Hant-TW", "HK")
    await conditions.set_locale(UDID, APP, "pt-BR", "")
    await conditions.locale_back(UDID, APP, "")
    begins = f"cmd locale set-app-locales {APP} --user current --locales "
    assert server.commands() == [f"{begins}zh-Hant-HK", f"{begins}pt-BR", f"{begins}''"]
    server.on("cmd locale get-app-locales", out=f"Locales for {APP} for user 0 are []\n")
    server.on("settings get system system_locales", out="de-DE,en-US\n")
    assert await conditions.region_language(UDID, APP) == "de"
    server.on("settings get system system_locales", out="null\n")
    assert await conditions.region_language(UDID, APP) == ""
    for said in ("no such app\n", "are [de; rm -rf /]\n"):
        server.on("cmd locale get-app-locales", out=said)
        with pytest.raises(ConditionRefused, match="nobody can tell"):
            await conditions.locale_was(UDID, APP)


async def test_pictures_have_a_folder_of_their_own_and_only_that_is_deleted(server: FakeAdbServer) -> None:
    conditions = tool(server)
    folder = await conditions.photos_was(UDID)
    assert folder != await conditions.photos_was(UDID)
    await conditions.set_photos(UDID, [("a/cat.jpg", b"cat"), ("x; rm -rf ~.png", b"dog")], folder)
    assert {path: data for (_, path), data in server.files.items()} == {
        f"{folder}/0.jpg": b"cat",
        f"{folder}/1.png": b"dog",
    }
    server.calls.clear()
    await conditions.photos_back(UDID, folder)
    looked = "content call --uri content://media --method scan_volume --arg external_primary"
    assert server.commands() == [f"rm -rf {folder}", looked]
    for other in ("/sdcard/Pictures", "/sdcard/Pictures/sim-mirror-", f"{folder}/../..", ""):
        with pytest.raises(ConditionRefused, match="not a folder this made"):
            await conditions.photos_back(UDID, other)


# -- what the app wrote ------------------------------------------------------------------------------------------------


async def test_the_scripts_are_run_as_the_app_and_only_one_that_can_be_debugged(server: FakeAdbServer) -> None:
    conditions = tool(server)
    server.on(f"run-as {APP} sh -c", out="signed in\n")
    assert await conditions.data_was(UDID, APP, "signed in") == {"aside": False}
    await conditions.set_data(UDID, APP, "signed in", True)
    await conditions.data_back(UDID, APP, {"aside": True}, late=False)
    await conditions.keep_data(UDID, APP, "two words")
    asked = server.commands()
    assert all(command.startswith(f"run-as {APP} sh -c ") for command in asked)
    ends = ["''", "late", "'signed in'", "''", "late", "'two words'"]
    assert [command.endswith(f"sh {APP} {end}") for command, end in zip(asked, ends, strict=True)] == [True] * 6
    with pytest.raises(ConditionRefused, match=r"none named “other” was kept .* Kept: signed in"):
        await conditions.data_was(UDID, APP, "other")
    with pytest.raises(ConditionRefused, match="no Android app"):
        await conditions.data_was(UDID, "notes", "")
    with pytest.raises(AdbError, match="not a package"):
        await conditions.set_data(UDID, "a.b; rm -rf /", "", True)
    server.on(f"run-as {APP}", err=f"run-as: package not debuggable: {APP}\n", code=1)
    with pytest.raises(ConditionRefused, match=r"not debuggable.*can be debugged"):
        await conditions.data_was(UDID, APP, "")
    with pytest.raises(AdbError, match="not debuggable"):
        await conditions.set_data(UDID, APP, "", True)


def tree(folder: Path) -> dict[str, str]:
    return {
        str(one.relative_to(folder)): f"-> {os.readlink(one)}" if one.is_symlink() else one.read_text()
        for one in sorted(folder.rglob("*"))
        if one.is_symlink() or one.is_file()
    }


def device_tools(folder: Path) -> dict[str, str]:
    """The environment of a shell that has what a device's has: `flock`, which a Mac does not have, asked of the system
    in the same way."""
    if shutil.which("flock") is None:
        folder.mkdir(parents=True, exist_ok=True)
        asks = "import fcntl, sys; fcntl.flock(int(sys.argv[2]), fcntl.LOCK_EX | fcntl.LOCK_NB)"
        (folder / "flock").write_text(
            f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -ISc '{asks}' \"$@\" 2> /dev/null\n"
        )
        (folder / "flock").chmod(0o755)
    return {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}"}


class Folder:
    """An app's own folder, and a shell in it."""

    def __init__(self, root: Path) -> None:
        self.at = root / APP
        self.env = device_tools(root / "tools")
        for name, text in {
            "files/Заметка 📝.txt": "Milk",
            "shared_prefs/a b.xml": "dark",
            ".h": "h",
            "..x": "x",
        }.items():
            (self.at / name).parent.mkdir(parents=True, exist_ok=True)
            (self.at / name).write_text(text)
        (root / "others.txt").write_text("not the app's")
        (self.at / "out").symlink_to(root)
        (self.at / "nowhere").symlink_to("gone")
        (self.at / "lib").symlink_to(root)
        self.had = tree(self.at)

    def run(self, script: str, state: str = "", *, before: str = "") -> subprocess.CompletedProcess[str]:
        words = ["sh", "-c", before + script, "sh", APP, state]
        return subprocess.run(words, cwd=self.at, env=self.env, capture_output=True, text=True, check=False, timeout=20)


@pytest.mark.allow_subprocess
def test_an_app_s_folder_is_emptied_and_given_back_whole(tmp_path: Path) -> None:
    app = Folder(tmp_path)
    assert app.run(android.PUT_BACK).returncode == 0 and tree(app.at) == app.had, "nothing is aside, nothing happens"
    assert app.run(android.SET_ASIDE).returncode == 0
    assert sorted(one.name for one in app.at.iterdir()) == [".sim-mirror", "lib"]
    (app.at / "files").mkdir()
    (app.at / "files" / "new.txt").write_text("from the walkthrough")
    (app.at / "later").symlink_to(tmp_path)
    again = app.run(android.SET_ASIDE)
    assert again.returncode == 8 and "already" in again.stderr
    assert app.run(android.PUT_BACK).returncode == 0
    assert tree(app.at) == app.had and (tmp_path / "others.txt").read_text() == "not the app's"
    assert not (app.at / ".sim-mirror").exists(), "nothing is left behind"
    app.run(android.SET_ASIDE)
    (app.at / "files").mkdir()
    (app.at / "files" / "new.txt").write_text("a person's own")
    assert app.run(android.PUT_BACK, "late").returncode == 0
    [new] = (app.at / ".sim-mirror" / "found").glob("*/files/new.txt")
    assert new.read_text() == "a person's own" and tree(app.at / "files") == {"Заметка 📝.txt": "Milk"}


@pytest.mark.allow_subprocess
def test_a_state_is_kept_in_the_app_s_folder_and_given(tmp_path: Path) -> None:
    app = Folder(tmp_path)
    assert app.run(android.KEPT).stdout == ""
    assert app.run(android.KEEP, "signed in").returncode == 0
    (app.at / ".h").write_text("later")
    assert app.run(android.SET_ASIDE, "other").returncode == 7 and (app.at / ".h").read_text() == "later"
    assert app.run(android.SET_ASIDE, "signed in").returncode == 0
    assert (app.at / ".h").read_text() == "h" and (app.at / "..x").read_text() == "x"
    assert app.run(android.PUT_BACK).returncode == 0
    assert (app.at / ".h").read_text() == "later"
    assert app.run(android.KEEP, "signed in").returncode == 0 and app.run(android.KEPT).stdout == "signed in\n"
    assert (app.at / ".sim-mirror" / "states" / "signed in" / ".h").read_text() == "later"


@pytest.mark.allow_subprocess
def test_ended_at_any_step_the_next_gives_it_back_whole(tmp_path: Path) -> None:
    # Each command that changes something counts down, and at none left the shell is killed before it does it.
    counting = """
end() { left=$((left - 1)); if [ "$left" -lt 0 ]; then kill -9 $$; fi; }
mv() { end; command mv "$@"; }
rm() { end; command rm "$@"; }
cp() { end; command cp "$@"; }
rmdir() { end; command rmdir "$@"; }
"""
    ended = {android.SET_ASIDE: 0, android.PUT_BACK: 0}
    for killed in ended:
        for at in range(40):
            app = Folder(tmp_path / f"{len(killed)}-{at}")
            app.run(android.KEEP, "signed in")
            before = f"left={at}\n{counting}"
            first = app.run(android.SET_ASIDE, "signed in", before=before if killed is android.SET_ASIDE else "")
            if killed is android.PUT_BACK:
                (app.at / "new.txt").write_text("from the walkthrough")
                first = app.run(killed, before=before)
            assert app.run(android.PUT_BACK, "late").returncode == 0
            found = {name: text for name, text in tree(app.at).items() if not name.startswith(".sim-mirror")}
            assert found == app.had, f"ended before change {at}"
            if first.returncode == 0:
                break
            ended[killed] += 1
    assert min(ended.values()) >= 8


@pytest.mark.allow_subprocess
@pytest.mark.parametrize("script", [android.SET_ASIDE, android.PUT_BACK, android.KEEP, android.KEPT])
def test_a_script_does_nothing_in_any_other_folder(tmp_path: Path, script: str) -> None:
    app = Folder(tmp_path)
    done = subprocess.run(
        ["sh", "-c", script, "sh", APP, "x"], cwd=tmp_path, capture_output=True, text=True, check=False, timeout=20
    )
    assert done.returncode == 9 and "not in the folder" in done.stderr and tree(app.at) == app.had


async def test_all_a_file_needs_is_arranged_and_put_back_newest_first(server: FakeAdbServer) -> None:
    async def serial_of(udid: str) -> str:
        return SERIAL

    control = AndroidControl(Adb(server.address), serial_of)
    can = frozenset({Capability.APPEARANCE, Capability.ACCESSIBILITY})
    here: Any = SimpleNamespace(
        udid=UDID, kind="android", capabilities=can, connector="scrcpy", developer_dir="", changes=DeviceChanges()
    )
    server.on("cmd locale get-app-locales", out=f"Locales for {APP} for user 0 are [en-US]\n")
    server.on("settings get system font_scale", out="1.07\n")
    server.on("cmd uimode night", out="Night mode: custom_schedule\n")
    for quiet in ("settings put", "am force-stop", f"run-as {APP} sh -c"):
        server.on(quiet)
    conditions = DeviceConditions()
    with pytest.raises(ConditionRefused, match="push: no tool can have a push message arrive for an Android app"):
        await conditions.arrange(here, control, Needs("clean", push="Kim"), APP, may_stay=True)
    needs = Needs(
        "clean", {"camera": "allow"}, region="AT", photos=("cat.jpg",), appearance="dark", text_size="extra-large"
    )
    server.calls.clear()
    arranged = await conditions.arrange(here, control, needs, APP, beside=lambda name: b"cat")
    assert arranged.launch == [] and arranged.then is None
    done = server.commands()
    assert f"cmd locale set-app-locales {APP} --user current --locales en-AT" in done
    assert "settings put system font_scale 1.15" in done
    [kept] = [what for what in conditions.left(UDID) if what.startswith("photos ")]
    folder = kept.partition(" ")[2]
    assert list(conditions.left(UDID)) == [
        f"data {APP}", f"permissions {APP}", f"locale {APP}", kept, "appearance", "text_size",
    ]  # fmt: skip
    server.calls.clear()
    assert await conditions.put_back(here, control) == [] and conditions.left(UDID) == {}
    back = server.commands()
    order = [
        "settings put system font_scale 1.07",
        "cmd uimode night custom_schedule",
        f"rm -rf {folder}",
        f"cmd locale set-app-locales {APP} --user current --locales en-US",
        f"pm grant {APP} android.permission.CAMERA",
        f"am force-stop {APP}",
    ]
    assert [back.index(one) for one in order] == sorted(back.index(one) for one in order)
    assert back[-1].startswith(f"run-as {APP} sh -c"), "what it wrote comes back last"


async def test_one_permission_that_fails_holds_none_of_the_others(server: FakeAdbServer) -> None:
    conditions = tool(server)
    was = {"android.permission.CAMERA": [True, "USER_SET"], "android.permission.READ_CONTACTS": [True, "USER_SET"]}
    server.on(f"pm grant {APP} android.permission.CAMERA", err="Security exception\n", code=255)
    with pytest.raises(AdbError, match="Security exception"):
        await conditions.permissions_back(UDID, APP, was)
    assert f"pm grant {APP} android.permission.READ_CONTACTS" in server.commands()


async def test_what_was_written_since_and_what_is_lost_are_said(
    server: FakeAdbServer, caplog: pytest.LogCaptureFixture
) -> None:
    conditions = tool(server)
    server.on(f"run-as {APP} sh -c", out=".sim-mirror/found/17\n")
    await conditions.data_back(UDID, APP, {"aside": True}, late=True)
    assert "is kept in .sim-mirror/found/17" in caplog.text
    server.on(f"run-as {APP} sh -c", out="nothing\n")
    await conditions.data_back(UDID, APP, {"aside": False}, late=True)
    with pytest.raises(
        Lost, match="is set aside any more: it is back already, or the app was removed or its data cleared"
    ):
        await conditions.data_back(UDID, APP, {"aside": True}, late=False)


@pytest.mark.parametrize("code", [android.NO_LOCK, android.BUSY])
async def test_a_device_without_a_lock_or_with_a_command_still_at_work_is_refused_before_anything_is_moved(
    server: FakeAdbServer, code: int
) -> None:
    server.on(f"run-as {APP} sh -c", err="why\n", code=code)
    with pytest.raises(ConditionRefused, match=r"^state: why$"):
        await tool(server).data_was(UDID, APP, "")


async def test_a_state_on_a_real_phone_is_given_only_when_somebody_said_it_may(server: FakeAdbServer) -> None:
    phone = "adb-Pixel-8-0a1b2c"

    async def serial_of(udid: str) -> str:
        return SERIAL

    control = AndroidControl(Adb(server.address), serial_of)
    here: Any = SimpleNamespace(
        udid=phone,
        kind="android",
        capabilities=frozenset(),
        connector="scrcpy",
        developer_dir="",
        changes=DeviceChanges(),
    )
    for quiet in ("am force-stop", f"run-as {APP} sh -c"):
        server.on(quiet)
    conditions = DeviceConditions()
    with pytest.raises(ConditionRefused, match="would be lost if the app had Android clear all its data"):
        await conditions.arrange(here, control, Needs("clean"), APP)
    assert server.commands() == [] and conditions.left(phone) == {}
    await conditions.arrange(here, control, Needs("clean"), APP, may_stay=True)
    assert conditions.left(phone)[f"data {APP}"] == {"aside": True}, "written down once it is so"
    # The app was removed meanwhile: said once, and not tried for ever.
    server.on(f"run-as {APP} sh -c", out="nothing\n")
    assert await conditions.put_back(here, control) == [f"data {APP}"] and conditions.left(phone) == {}


@pytest.mark.allow_subprocess
def test_a_command_whose_connection_was_lost_is_waited_for(tmp_path: Path) -> None:
    app = Folder(tmp_path)
    app.run(android.KEEP, "signed in")
    (app.at / ".h").write_text("later")
    had = {name: text for name, text in tree(app.at).items() if not name.startswith(".sim-mirror")}
    begun = tmp_path / "begun"
    slow = f'cp() {{ : > "{begun}"; while [ ! -e "{begun}.on" ]; do command sleep 0.02; done; command cp "$@"; }}\n'
    words = ["sh", "-c", slow + android.SET_ASIDE, "sh", APP, "signed in"]
    with subprocess.Popen(words, cwd=app.at, env=app.env) as first:
        while not begun.exists() and first.poll() is None:
            time.sleep(0.01)
        refused = app.run(android.PUT_BACK, before="sleep() { :; }\n")
        # The next one waits, and meanwhile the first ends.
        waited = app.run(android.PUT_BACK, before=f'sleep() {{ : > "{begun}.on"; command sleep 0.3; }}\n')
        Path(f"{begun}.on").touch()
        assert first.wait(20) == 0
    assert refused.returncode == android.BUSY and "still works" in refused.stderr
    assert waited.returncode == 0
    assert {name: text for name, text in tree(app.at).items() if not name.startswith(".sim-mirror")} == had


@pytest.mark.allow_subprocess
def test_without_a_lock_nothing_is_moved(tmp_path: Path) -> None:
    app = Folder(tmp_path)
    none = 'command() { [ "$2" != flock ]; }\n'
    broken = "flock() { return 1; }\nsleep() { :; }\n"
    for before, code in ((none, android.NO_LOCK), (broken, android.BUSY)):
        for script in (android.KEPT, android.SET_ASIDE, android.PUT_BACK, android.KEEP):
            assert app.run(script, "x", before=before).returncode == code and tree(app.at) == app.had
