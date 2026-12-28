# SPDX-License-Identifier: Apache-2.0
"""How a device is brought to where a walkthrough begins, and gets back what it had: on a simulator through simctl and
its folder, and on every other kind as far as it goes."""

from __future__ import annotations

import asyncio
import errno
import json
import plistlib
import shutil
import sqlite3
from contextlib import closing, suppress
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sim_mirror.connectors.base import Capability
from sim_mirror.core.conditions import PUSH_MAX, ConditionRefused, DeviceConditions, launch_arguments
from sim_mirror.core.control import DisplayState, SimulatorControl
from sim_mirror.core.device_changes import ChangeJournal, Changes, DeviceChanges, Left
from sim_mirror.core.simulator_conditions import SimulatorConditions
from sim_mirror.flows.model import Needs
from sim_mirror.flows.schema import NEEDS, UNPROVED
from sim_mirror.platform.app_data import Shelf
from sim_mirror.platform.device_data import DEVICES_DIR_ENV
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.platform.simctl import Simctl, SimctlError
from sim_mirror.platform.xcrun import XcrunResult
from sim_mirror.testing.fakes import BOOTED_UDID as UDID
from sim_mirror.testing.fakes import FakeControl, FakeXcrun

APP, OTHER = "com.example.notes", "com.example.other"
CAN = frozenset({Capability.APPEARANCE, Capability.ACCESSIBILITY, Capability.LOCATION})
SERVICES = {"camera": "kTCCServiceCamera", "photos": "kTCCServicePhotos", "contacts": "kTCCServiceAddressBook"}


def device(kind: str = "simulator", **more: Any) -> Any:
    named = {"udid": UDID, "kind": kind, "capabilities": CAN, "connector": "idb", "developer_dir": "/X"}
    return SimpleNamespace(**{**named, "changes": DeviceChanges(), **more})


class Simulator:
    """A simulator's folder with an app in it, and a simctl that answers for it."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv(DEVICES_DIR_ENV, str(root))
        self.data = root / UDID / "data"
        self.home = self.data / "Containers" / "Data" / "Application" / "A1"
        self.groups = {
            name: self.data / "Containers" / "Shared" / "AppGroup" / name for name in ("group.own", "group.shared")
        }
        for folder in (self.home / "Documents", *self.groups.values()):
            folder.mkdir(parents=True)
            (folder / "note.txt").write_text("Milk")
        for bundle in (APP, OTHER):
            path = self.data / "Containers" / "Bundle" / "Application" / bundle / "It.app"
            path.mkdir(parents=True)
            (path / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": bundle}))
        broken = self.data / "Containers" / "Bundle" / "Application" / "B" / "Broken.app"
        broken.mkdir(parents=True)
        (broken / "Info.plist").write_text("no plist")
        (self.data / "Library" / "TCC").mkdir(parents=True)
        with closing(sqlite3.connect(self.data / "Library" / "TCC" / "TCC.db")) as db:
            db.execute("CREATE TABLE access (service TEXT, client TEXT, auth_value INTEGER)")
        self.xcrun = FakeXcrun()
        self.xcrun.on("simctl")
        self.xcrun.on("simctl", "get_app_container", then=self.container)
        self.look = {"appearance": "light", "content_size": "large"}
        self.xcrun.on("simctl", "ui", then=self.ui)
        self.xcrun.on("simctl", "addmedia", then=self.added)
        self.control = SimulatorControl(Simctl(self.xcrun))
        self.pictures: list[bytes] = []

    def container(self, args: tuple[str, ...]) -> XcrunResult:
        bundle, what = args[3], args[4]
        if bundle not in (APP, OTHER):
            return XcrunResult(2, "", "No such file or directory", b"")
        if what == "data":
            return XcrunResult(0, f"{self.home}\n", "", b"")
        theirs = self.groups if bundle == APP else {"group.shared": self.groups["group.shared"]}
        return XcrunResult(0, "".join(f"{name}\t{folder}\n" for name, folder in theirs.items()), "", b"")

    def ui(self, args: tuple[str, ...]) -> XcrunResult:
        if len(args) > 4:
            self.look[args[3]] = args[4]
        return XcrunResult(0, self.look.get(args[3], "disabled") + "\n", "", b"")

    def added(self, args: tuple[str, ...]) -> XcrunResult:
        self.pictures += [Path(path).read_bytes() for path in args[3:]]
        return XcrunResult(0, "", "", b"")

    def answer(self, service: str, value: int, app: str = APP) -> None:
        with closing(sqlite3.connect(self.data / "Library" / "TCC" / "TCC.db")) as db:
            db.execute("INSERT INTO access VALUES (?, ?, ?)", (SERVICES[service], app, value))
            db.commit()

    def notes(self) -> list[str | None]:
        """What the app's own folder, its group and the one it shares hold."""
        files = [self.home / "Documents", *self.groups.values()]
        return [(one / "note.txt").read_text() if (one / "note.txt").exists() else None for one in files]

    def did(self, *words: str) -> list[tuple[str, ...]]:
        """The calls of simctl that change something, or those that begin so."""
        calls = [call.args[1:] for call in self.xcrun.calls]
        reads = ("get_app_container", "list")
        changed = [one for one in calls if one[0] not in reads and not (one[0] == "ui" and len(one) == 3)]
        return [one for one in changed if not words or one[: len(words)] == words]


@pytest.fixture
def sim(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Simulator:
    return Simulator(tmp_path / "devices", monkeypatch)


# -- a clean app and its states ----------------------------------------------------------------------------------------


async def test_a_clean_app_keeps_what_another_app_shares_and_gets_all_of_it_back(sim: Simulator) -> None:
    sim.answer("camera", 2)
    sim.answer("contacts", 3)
    sim.answer("photos", 0, OTHER)
    conditions = DeviceConditions()
    here = device()
    assert (await conditions.arrange(here, sim.control, Needs("clean"), APP)).launch == []
    assert sim.notes() == [None, None, "Milk"]
    stop = ("spawn", UDID, "launchctl", "stop", "com.apple.cfprefsd.xpc.daemon")
    assert sim.did()[:3] == [("terminate", UDID, APP), stop, stop], "its settings are written before they are moved"
    assert sorted(sim.did()[3:]) == [
        ("privacy", UDID, "reset", "camera", APP),
        ("privacy", UDID, "reset", "contacts", APP),
    ]
    assert list(conditions.left(UDID)) == [f"data {APP}", f"permissions {APP}"]
    sim.xcrun.calls.clear()
    (sim.home / "Documents" / "note.txt").write_text("from the walkthrough")
    assert await conditions.put_back(here, sim.control) == []
    assert sim.notes() == ["Milk", "Milk", "Milk"] and conditions.left(UDID) == {}
    assert sorted(sim.did("privacy")) == [
        ("privacy", UDID, "grant", "camera", APP),
        ("privacy", UDID, "grant", "contacts-limited", APP),
    ]
    assert sim.did()[-3:] == [("terminate", UDID, APP), stop, stop], "closed before its files come back"


async def test_a_state_that_was_kept_is_given_and_one_that_was_not_is_said(sim: Simulator) -> None:
    conditions, here = DeviceConditions(), device()
    await conditions.keep_state(here, sim.control, APP, "signed in")
    (sim.home / "Documents" / "note.txt").write_text("Bread")
    await conditions.arrange(here, sim.control, Needs("signed in"), APP)
    assert sim.notes()[0] == "Milk" and sim.did("privacy") == [], "what the app may use is no part of a state"
    await conditions.put_back(here, sim.control)
    assert sim.notes()[0] == "Bread"
    with pytest.raises(ConditionRefused, match=f"none named “other” was kept for {APP}.*Kept: signed in"):
        await conditions.arrange(here, sim.control, Needs("other"), APP)
    for name in ("clean", "keep", "../x", ""):
        with pytest.raises(ConditionRefused, match="cannot be the name"):
            await conditions.keep_state(here, sim.control, APP, name)
    with pytest.raises(ConditionRefused, match="no name of a state"):
        await conditions.arrange(here, sim.control, Needs("../x"), APP)
    with pytest.raises(ConditionRefused, match="not installed"):
        await conditions.arrange(here, sim.control, Needs("clean"), "com.example.gone")
    assert conditions.left(UDID) == {}


# -- what the app may use ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kept", "back"),
    [(None, ("reset", "location")), (1, ("revoke", "location")), (2, ("grant", "location")),
     (4, ("grant", "location-always"))],
)  # fmt: skip
async def test_a_permission_gets_the_answer_it_had(sim: Simulator, kept: int | None, back: tuple[str, str]) -> None:
    if kept is not None:
        clients = sim.data / "Library" / "Caches" / "locationd" / "clients.plist"
        clients.parent.mkdir(parents=True)
        clients.write_bytes(plistlib.dumps({f"i{APP}:": {"Authorization": kept}}))
    conditions, here = DeviceConditions(), device()
    needs = Needs(permissions={"location-always": "allow", "microphone": "refuse"})
    await conditions.arrange(here, sim.control, needs, APP)
    assert sim.did("privacy")[-2:] == [
        ("privacy", UDID, "grant", "location-always", APP),
        ("privacy", UDID, "revoke", "microphone", APP),
    ]
    sim.xcrun.calls.clear()
    await conditions.put_back(here, sim.control)
    assert sim.did("privacy") == [("privacy", UDID, *back, APP), ("privacy", UDID, "reset", "microphone", APP)]


async def test_an_answer_nobody_could_give_back_is_not_taken(sim: Simulator) -> None:
    conditions, here = DeviceConditions(), device()
    sim.answer("photos", 3)
    for needs in (Needs("clean"), Needs(permissions={"photos": "refuse"})):
        with pytest.raises(ConditionRefused, match="some of the photos"):
            await conditions.arrange(here, sim.control, needs, APP)
    for name, why in (("notifications", "no tool can answer for notifications"), ("flying", "“flying” is not one of")):
        with pytest.raises(ConditionRefused, match=why):
            await conditions.arrange(here, sim.control, Needs(permissions={name: "allow"}), APP)
    (sim.data / "Library" / "TCC" / "TCC.db").write_text("not a database")
    with pytest.raises(OSError, match="could not be read"):
        await conditions.arrange(here, sim.control, Needs(permissions={"photos": "refuse"}), APP)
    assert sim.did() == [] and conditions.left(UDID) == {} and sim.notes()[0] == "Milk", "nothing was changed"


# -- its language, its look, its place ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("language", "region", "given"),
    [("de", "AT", ["-AppleLanguages", "(de)", "-AppleLocale", "de_AT"]), ("pt-BR", "", ["-AppleLanguages", "(pt-BR)"]),
     ("pt-BR", "PT", ["-AppleLanguages", "(pt-BR)", "-AppleLocale", "pt_PT"]),
     ("zh-Hant-TW", "HK", ["-AppleLanguages", "(zh-Hant-TW)", "-AppleLocale", "zh-Hant_HK"])],
)  # fmt: skip
async def test_an_app_is_started_in_a_language_and_the_device_keeps_its_own(
    sim: Simulator, language: str, region: str, given: list[str]
) -> None:
    assert launch_arguments(language, region) == given
    needs = Needs(language=language, region=region)
    conditions = DeviceConditions()
    for kind, control in (("simulator", sim.control), ("physical", FakeControl()), ("mac", FakeControl())):
        assert (await conditions.arrange(device(kind), control, needs, APP)).launch == given
    assert conditions.left(UDID) == {} and sim.did() == [], "nothing to put back"


async def test_a_region_alone_goes_with_the_language_the_device_has(sim: Simulator) -> None:
    sim.xcrun.on("simctl", "spawn", UDID, "defaults", "read", "NSGlobalDomain", "AppleLocale", out="en_US@x=y\n")
    conditions = DeviceConditions()
    found = await conditions.arrange(device(), sim.control, Needs(region="AT"), APP)
    assert found.launch == ["-AppleLocale", "en_AT"]
    with pytest.raises(ConditionRefused, match="say the language beside it"):
        await conditions.arrange(device("physical"), FakeControl(), Needs(region="AT"), APP)
    for wrong in (Needs(language="de) (en"), Needs(language="de", region="at")):
        with pytest.raises(ConditionRefused, match="is none"):
            await conditions.arrange(device(), sim.control, wrong, APP)


async def test_the_look_and_the_place_are_put_back_newest_first(sim: Simulator) -> None:
    conditions, here = DeviceConditions(), device()
    here.changes.place = (1.5, 2.25)
    needs = Needs(place="48.21, 16.37", appearance="dark", text_size="extra-large")
    await conditions.arrange(here, sim.control, needs, "")
    assert sim.look == {"appearance": "dark", "content_size": "extra-large"}
    assert sim.did("location") == [("location", UDID, "set", "48.210000,16.370000")]
    sim.xcrun.calls.clear()
    await conditions.put_back(here, sim.control)
    assert sim.did() == [
        ("location", UDID, "set", "1.500000,2.250000"),
        ("ui", UDID, "content_size", "large"),
        ("ui", UDID, "appearance", "light"),
    ]
    here.changes.place = None
    await conditions.arrange(here, sim.control, Needs(place="1, 2"), "")
    await conditions.put_back(here, sim.control)
    assert sim.did()[-1] == ("location", UDID, "clear")


async def test_the_ledger_knows_where_a_device_was_put() -> None:
    ledger, control = DeviceChanges(), FakeControl()
    changes: Changes = ledger.on(control, UDID, remember=True)
    await changes.locate(1, 2)
    assert ledger.place == (1, 2)
    await changes.route([(1, 2), (3, 4)], 5)
    assert ledger.place == ()
    with pytest.raises(ConditionRefused, match="moving along a route"):
        await DeviceConditions().arrange(device(changes=ledger), control, Needs(place="1, 2"), "")
    await changes.clear_location()
    assert ledger.place is None
    await changes.locate(1, 2)
    await ledger.restore(control, UDID)
    assert ledger.place is None


async def test_what_cannot_be_read_or_set_is_not_changed(sim: Simulator) -> None:
    conditions = DeviceConditions()
    blind = FakeControl(display=DisplayState())
    with pytest.raises(ConditionRefused, match="appearance: nobody can tell what it is now"):
        await conditions.arrange(device("physical"), blind, Needs(appearance="dark"), "")
    with pytest.raises(ConditionRefused, match="“huge” is not one of"):
        await conditions.arrange(device(), sim.control, Needs(text_size="huge"), "")
    for word, value in (("place", "1, 2"), ("appearance", "dark"), ("text_size", "large")):
        with pytest.raises(ConditionRefused, match=f"{word}: the idb connector"):
            await conditions.arrange(device(capabilities=frozenset()), sim.control, Needs(**{word: value}), "")
    assert blind.calls == [] or all(call[0] == "display" for call in blind.calls)
    assert sim.did() == []


# -- what stays --------------------------------------------------------------------------------------------------------


async def test_pictures_and_a_message_come_only_when_somebody_said_they_may_stay(sim: Simulator) -> None:
    conditions, here = DeviceConditions(), device()
    files = {"a/cat.jpg": b"cat", "dog.png": b"dog", "all.json": b'{"aps": {"alert": "Kim", "badge": 2}, "note": 7}'}
    pictures = Needs(photos=("a/cat.jpg", "dog.png"))
    for needs in (pictures, Needs(push="Kim answered")):
        with pytest.raises(ConditionRefused, match="nobody said it may stay"):
            await conditions.arrange(here, sim.control, needs, APP, beside=files.__getitem__)
    assert sim.did() == []
    stay: dict[str, Any] = {"beside": files.__getitem__, "may_stay": True}
    await conditions.arrange(here, sim.control, pictures, "", **stay)
    assert sim.pictures == [b"cat", b"dog"] and conditions.left(UDID) == {}
    await conditions.arrange(here, sim.control, pictures, "", had_photos=True, **stay)
    assert len(sim.pictures) == 2, "an earlier try put them in"
    for push, payload in (
        ("Kim answered", {"aps": {"alert": "Kim answered", "sound": "default"}}),
        ("all.json", {"aps": {"alert": "Kim", "badge": 2}, "note": 7}),
    ):
        sim.xcrun.calls.clear()
        arranged = await conditions.arrange(here, sim.control, Needs(push=push), APP, **stay)
        assert arranged.then is not None and sim.did() == [], "it arrives once the app runs"
        await arranged.then()
        assert sim.did() == [("push", UDID, APP, "-")], "what it says is in no list of programs"
        assert json.loads(sim.xcrun.calls[-1].input_data or b"") == payload


@pytest.mark.parametrize(
    ("push", "why"),
    [("a.json", "is not JSON"), ("b.apns", "no push message"), ("c.json", "cannot be read: gone"),
     ("x" * PUSH_MAX, "may hold 4,096 bytes"), ("deep.json", "is not JSON")],
)  # fmt: skip
async def test_a_message_that_is_none_is_said_before_anything_is_changed(sim: Simulator, push: str, why: str) -> None:
    def beside(name: str) -> bytes:
        if name == "c.json":
            raise OSError("gone")
        return {"a.json": b"{", "b.apns": b"[]", "deep.json": b"[" * 200_000}[name]

    needs = Needs("clean", push=push)
    with pytest.raises(ConditionRefused, match=why):
        await DeviceConditions().arrange(device(), sim.control, needs, APP, beside=beside, may_stay=True)
    with pytest.raises(ConditionRefused, match="nobody said where"):
        await DeviceConditions().arrange(device(), sim.control, Needs(photos=("a",)), APP, may_stay=True)
    assert sim.did() == [] and sim.notes()[0] == "Milk"


# -- what a kind of device has no tool for -----------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["physical", "mac"])
async def test_what_has_no_tool_is_said_with_the_kind_of_device(kind: str) -> None:
    conditions, control = DeviceConditions(), FakeControl()
    for needs in (Needs("clean"), Needs(permissions={"camera": "allow"}), Needs(photos=("a",)), Needs(push="x")):
        with pytest.raises(ConditionRefused, match=r"no tool can do that on a (real iPhone or iPad|macOS app)"):
            await conditions.arrange(device(kind), control, needs, APP, may_stay=True)
    with pytest.raises(ConditionRefused, match="no tool can keep one"):
        await conditions.keep_state(device(kind), control, APP, "x")
    assert (await conditions.arrange(device(kind), control, Needs("keep"), APP)).then is None
    assert control.calls == []


async def test_no_and_slow_network_are_read_and_never_done(sim: Simulator) -> None:
    assert set(UNPROVED) == {"network"} and set(UNPROVED) < set(NEEDS)
    for network in ("none", "slow"):
        with pytest.raises(ConditionRefused, match="no way to cut or slow the network"):
            await DeviceConditions().arrange(device(), sim.control, Needs("clean", network=network), APP)
    assert sim.did() == []


@pytest.mark.parametrize("word", ["state", "permissions", "language", "push"])
async def test_what_is_an_app_s_needs_one(sim: Simulator, word: str) -> None:
    value: Any = {"camera": "allow"} if word == "permissions" else "de"
    with pytest.raises(ConditionRefused, match=f"{word}: it is an app's"):
        await DeviceConditions().arrange(device(), sim.control, Needs(**{word: value}), "")


# -- after a failure ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("fails", ["spawn", "privacy", "ui", "location"])
async def test_whatever_fails_in_the_middle_all_of_it_is_put_back(sim: Simulator, fails: str) -> None:
    sim.answer("camera", 2)
    conditions, here = DeviceConditions(), device()
    needs = Needs("clean", {"camera": "refuse"}, place="1, 2", appearance="dark")

    def broken(args: tuple[str, ...]) -> XcrunResult:
        if args[0] == "ui" and len(args) == 3:
            return sim.ui(("simctl", *args))
        return XcrunResult(1, "", "it broke", b"")

    working = list(sim.xcrun._answers)
    sim.xcrun.on("simctl", fails, then=lambda args: broken(args[1:]))
    with pytest.raises(SimctlError, match="it broke"):
        await conditions.arrange(here, sim.control, needs, APP)
    sim.xcrun._answers[:] = working
    assert await conditions.put_back(here, sim.control) == []
    assert sim.notes() == ["Milk"] * 3 and sim.look["appearance"] == "light" and conditions.left(UDID) == {}
    if fails in ("ui", "location"):
        assert sim.did("privacy")[-1] == ("privacy", UDID, "grant", "camera", APP)


async def test_what_cannot_be_put_back_is_said_and_tried_again_by_the_next_program(
    sim: Simulator, tmp_path: Path
) -> None:
    folder = tmp_path / "left"
    conditions, here = DeviceConditions(folder), device()
    await conditions.arrange(here, sim.control, Needs("clean", appearance="dark"), APP)
    working = list(sim.xcrun._answers)
    sim.xcrun.on("simctl", "get_app_container", rc=1, err="current state: Shutdown")
    assert await conditions.put_back(here, sim.control) == [f"data {APP}"]
    assert sim.look["appearance"] == "light", "the rest is put back"
    sim.xcrun._answers[:] = working
    (sim.home / "Documents" / "note.txt").write_text("a person's own")
    later = DeviceConditions(folder)
    assert later.waiting() == [UDID] and later.developer_dir(UDID) == "/X" and later.developer_dir("none") == ""
    assert await later.put_back_on(sim.control, UDID) == []
    assert sim.notes() == ["Milk"] * 3 and later.waiting() == [] and DeviceConditions(folder).waiting() == []
    [new] = (sim.data / "sim-mirror" / APP / "data" / "found").glob("*/Documents/note.txt")
    assert new.read_text() == "a person's own", "somebody used the app since: that is not deleted"
    # And one that nobody wrote down here, of another program: what is set aside is what the app had.
    await DeviceConditions().arrange(here, sim.control, Needs("clean"), APP)
    await conditions.arrange(here, sim.control, Needs("clean"), APP)
    await conditions.put_back(here, sim.control)
    assert sim.notes() == ["Milk"] * 3
    assert (folder / f"{UDID}.json").stat().st_mode & 0o077 == 0


async def test_somebody_who_gives_up_in_the_middle_leaves_nothing_half_done(
    sim: Simulator, monkeypatch: pytest.MonkeyPatch
) -> None:
    conditions, here = DeviceConditions(), device()
    began, on = asyncio.Event(), asyncio.Event()
    real = SimulatorConditions.set_data

    async def slowly(self: SimulatorConditions, *args: Any) -> None:
        began.set()
        await on.wait()
        await real(self, *args)
        raise DeviceControlError("and it failed at the end")

    monkeypatch.setattr(SimulatorConditions, "set_data", slowly)
    arranging = asyncio.create_task(conditions.arrange(here, sim.control, Needs("clean"), APP))
    await began.wait()
    arranging.cancel()
    with pytest.raises(asyncio.CancelledError):
        await arranging
    back = asyncio.create_task(conditions.put_back(here, sim.control))
    await asyncio.sleep(0.01)
    assert not back.done(), "what was begun is finished first"
    on.set()
    assert await back == [] and sim.notes() == ["Milk"] * 3


async def test_what_the_first_change_replaced_is_what_the_device_had(sim: Simulator) -> None:
    conditions, here = DeviceConditions(), device()
    await conditions.arrange(here, sim.control, Needs(appearance="dark"), "")
    await conditions.arrange(here, sim.control, Needs(appearance="dark"), "")
    await conditions.put_back(here, sim.control)
    assert sim.look["appearance"] == "light"


async def test_what_nobody_knows_how_to_put_back_stays_written_down(sim: Simulator, tmp_path: Path) -> None:
    ChangeJournal(tmp_path / f"{UDID}.json").write(UDID, Left("", {"mood": "good", f"data {APP}": ["data"]}))
    conditions = DeviceConditions(tmp_path)
    assert await conditions.put_back_on(sim.control, UDID) == ["mood"]
    assert await conditions.put_back_on(FakeControl(), UDID) == ["mood"]
    ChangeJournal(tmp_path / f"{UDID}.json").write(UDID, Left("", {f"data {APP}": ["data", "group.gone"]}))
    assert await conditions.put_back_on(FakeControl(), UDID) == [f"data {APP}"]
    assert await conditions.put_back_on(sim.control, UDID) == [f"data {APP}"], "a folder is gone"


async def test_a_simulator_s_tool_has_nothing_of_a_language_or_pictures_to_put_back() -> None:
    tool = SimulatorConditions(Simctl(FakeXcrun()))
    assert await tool.locale_was(UDID, APP) is None and await tool.photos_was(UDID) is None
    await tool.locale_back(UDID, APP, None)
    await tool.photos_back(UDID, None)
    with pytest.raises(ConditionRefused, match="as it starts"):
        await tool.set_locale(UDID, APP, "de", "")


# -- one failure after another -----------------------------------------------------------------------------------------


def broken_while(sim: Simulator, *words: str) -> list[bool]:
    """simctl fails for these words until what this answers is emptied."""
    failing = [True]
    usual = {"get_app_container": sim.container}.get(words[0], lambda args: XcrunResult(0, "", "", b""))
    sim.xcrun.on("simctl", *words, then=lambda args: XcrunResult(1, "", "broken", b"") if failing else usual(args))
    return failing


async def test_a_second_walkthrough_adds_to_what_the_first_could_not_give_back(sim: Simulator) -> None:
    sim.answer("camera", 2)
    sim.answer("photos", 2)
    conditions, here = DeviceConditions(), device()
    await conditions.arrange(here, sim.control, Needs("clean", {"camera": "refuse"}), APP)
    failing = broken_while(sim, "terminate")
    refused = broken_while(sim, "privacy")
    assert len(await conditions.put_back(here, sim.control)) == 2
    failing.clear()
    refused.clear()
    # The other app that shares a folder is gone: one more is this app's own now.
    shutil.rmtree(sim.data / "Containers" / "Bundle" / "Application" / OTHER)
    await conditions.arrange(here, sim.control, Needs("clean", {"microphone": "allow"}), APP)
    assert sim.notes() == [None] * 3
    left = conditions.left(UDID)
    assert left[f"data {APP}"] == ["data", "group.own", "group.shared"]
    assert left[f"permissions {APP}"] == {"camera": "granted", "photos": "granted", "microphone": None}
    assert await conditions.put_back(here, sim.control) == [] and sim.notes() == ["Milk"] * 3


async def test_what_a_person_wrote_is_kept_also_when_the_next_change_fails_at_once(
    sim: Simulator, monkeypatch: pytest.MonkeyPatch
) -> None:
    conditions, here = DeviceConditions(), device()
    await conditions.arrange(here, sim.control, Needs("clean"), APP)
    failing = broken_while(sim, "terminate")
    assert await conditions.put_back(here, sim.control) == [f"data {APP}"]
    failing.clear()
    (sim.home / "Documents" / "note.txt").write_text("a person's own")

    async def fails(self: SimulatorConditions, *args: Any) -> None:
        raise SimctlError("broken")

    with monkeypatch.context() as patched:
        patched.setattr(SimulatorConditions, "set_data", fails)
        with pytest.raises(SimctlError):
            await conditions.arrange(here, sim.control, Needs("clean"), APP)
    assert await conditions.put_back(here, sim.control) == [] and sim.notes()[0] == "Milk"
    assert "a person's own" in [one.read_text() for one in sim.data.rglob("note.txt")]


class Killed(BaseException):
    pass


@pytest.mark.parametrize("at", range(9))
async def test_settings_still_in_memory_are_written_before_the_files_move_wherever_it_is_killed(
    sim: Simulator, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: int
) -> None:
    settings = sim.home / "Library" / "Preferences" / f"{APP}.plist"
    settings.parent.mkdir(parents=True)
    settings.write_text("the person's, older")
    held = ["the person's"]

    def stopped(args: tuple[str, ...]) -> XcrunResult:
        """The job writes what it still holds, wherever the app's folder is as it does."""
        if held:
            settings.parent.mkdir(parents=True, exist_ok=True)
            settings.write_text(held.pop())
        return XcrunResult(0, "", "", b"")

    sim.xcrun.on("simctl", "spawn", then=stopped)
    here, steps = device(), iter(range(100))
    with monkeypatch.context() as patched:
        # The program is killed before one of its steps: before the job is stopped, between the moves, after them.
        for owner, name in (
            (Simctl, "forget_settings"),
            (Shelf, "set_aside"),
            (Shelf, "put_back"),
            (Simctl, "app_data"),
        ):
            real = getattr(owner, name)

            def step(*args: Any, real: Any = real, **more: Any) -> Any:
                if next(steps) == at:
                    raise Killed
                return real(*args, **more)

            patched.setattr(owner, name, step)
        with suppress(Killed):
            await DeviceConditions(tmp_path / "left").arrange(here, sim.control, Needs("clean"), APP)
    if not settings.exists():
        held.append("the walkthrough's")
    assert await DeviceConditions(tmp_path / "left").put_back(here, sim.control) == []
    untouched = settings.read_text() == "the person's, older" and held == ["the person's"]
    assert untouched or settings.read_text() == "the person's", "what the walkthrough set is nowhere"
    assert sim.notes() == ["Milk"] * 3


async def test_a_full_disk_holds_nothing_back_and_it_is_not_put_back_twice(
    sim: Simulator, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conditions, here = DeviceConditions(tmp_path), device()
    await conditions.arrange(here, sim.control, Needs("clean", appearance="dark"), APP)

    def full(self: ChangeJournal, udid: str, left: Left) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(ChangeJournal, "write", full)
        assert await conditions.put_back(here, sim.control) == []
    assert sim.notes()[0] == "Milk" and sim.look["appearance"] == "light" and conditions.left(UDID) == {}
    sim.look["appearance"] = "dark"
    assert await conditions.put_back(here, sim.control) == [] and sim.look["appearance"] == "dark", "a person's choice"
    await conditions.arrange(here, sim.control, Needs(appearance="light"), "")
    assert await conditions.put_back(here, sim.control) == [] and sim.look["appearance"] == "dark"
    assert DeviceConditions(tmp_path).waiting() == []


async def test_one_permission_that_cannot_come_back_holds_none_of_the_others(sim: Simulator) -> None:
    for one in ("camera", "contacts", "photos"):
        sim.answer(one, 2)
    conditions, here = DeviceConditions(), device()
    wanted = dict.fromkeys(("camera", "contacts", "photos"), "refuse")
    await conditions.arrange(here, sim.control, Needs(permissions=wanted), APP)
    broken_while(sim, "privacy", UDID, "grant", "camera")
    assert await conditions.put_back(here, sim.control) == [f"permissions {APP}"]
    assert [call[3] for call in sim.did("privacy", UDID, "grant")] == ["camera", "contacts", "photos"]
