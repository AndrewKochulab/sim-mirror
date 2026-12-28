# SPDX-License-Identifier: Apache-2.0
"""SimMirror's own driver: one file played on the fake of each kind of device, a person's hand in the middle, a device
that goes, and what each deed becomes on each kind."""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
import io
import itertools
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image
from tests.unit.core.test_actions_named import node

from sim_mirror.connectors.base import Capability, ConnectorError, Shot
from sim_mirror.core.actions import ActionError
from sim_mirror.core.drivers import Held
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.mac_backend import MacBackend
from sim_mirror.core.manager import SimulatorUnavailable
from sim_mirror.core.runtime import Runtime
from sim_mirror.core.things import Spot
from sim_mirror.flows import device_driver as driving
from sim_mirror.flows.beside import needs_beside
from sim_mirror.flows.device_driver import PERSON, DeviceDriver, link_kinds
from sim_mirror.flows.driver import FlowDeed, FlowThing, FlowTrouble
from sim_mirror.flows.player import FlowPlayer, FlowResult
from sim_mirror.flows.read import read_walkthrough
from sim_mirror.perception.audit import Finding
from sim_mirror.platform.device_data import DEVICES_DIR_ENV
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.platform.macos import MacApp
from sim_mirror.platform.xcrun import XcrunResult
from sim_mirror.scope import Scope
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import (
    BOOTED_UDID,
    EMULATOR_UDID,
    FULL_CONTROL,
    PHONE_UDID,
    FakeAndroidBackend,
    FakeConnector,
    FakeInputPause,
    FakePhoneBackend,
)
from sim_mirror.testing.macos import FakeMacApp, FakeMacOS
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.tools.audit import Audited

APP = "com.example.notes"
MAC = MacApp(APP, "Notes", "/Applications/Notes.app", 101)
WHO = Caller(scope(), key="run-1", title="Walkthrough")
UDIDS = {"simulator": BOOTED_UDID, "physical": PHONE_UDID, "android": EMULATOR_UDID, "mac": MAC.id}
KINDS = list(UDIDS)
FILE = f"""
name: A note is kept
app: {APP}
always: not-blank
steps:
  - press: {{button: New note}}
    see: {{field: Title}}
  - type: {{into: {{field: Title}}, text: Milk}}
    see: {{field: Title, value: Milk}}
  - press: {{button: Save}}
    see: [{{text: Milk}}, {{button: New note}}]
    gone: {{button: Save}}
  - hold: {{text: Milk}}
  - swipe: up
  - relaunch
  - see: {{button: New note}}
"""


class Notes(FakeMacApp):
    """A notes app that answers a finger and a pointer alike, whatever kind of device shows it."""

    def __init__(self) -> None:
        super().__init__(gestures=True)
        self.writing: str | None = None
        self.notes: list[str] = []
        #: Told of each press, before it does anything.
        self.pressed: Any = lambda name: None
        self.presses: list[str] = []
        self.reads = 0

    def on_screen(self) -> list[dict[str, Any]]:
        if self.writing is not None:
            field = node("TextField", "Title", 200, value=self.writing)
            return [node("Button", "Save", 80, x=300, w=80), field]
        kept = [node("StaticText", note, 200 + 60 * at) for at, note in enumerate(self.notes)]
        return [node("Button", "New note", 80, x=300, w=100), *kept]

    async def accessibility(self) -> dict[str, Any]:
        self.reads += 1
        return {"elements": [node("Application", "Notes", 0, *self.on_screen(), h=874, w=402)]}

    def press(self, x: float, y: float) -> None:
        for one in self.on_screen():
            box = one["frame"]
            if box["x"] <= x <= box["x"] + box["width"] and box["y"] <= y <= box["y"] + box["height"]:
                name = one["AXLabel"] if "AXLabel" in one else one["label"]
                self.presses.append(name)
                self.pressed(name)
                if name == "New note":
                    self.writing = ""
                elif name == "Save":
                    self.notes.append(self.writing or "")
                    self.writing = None

    async def hid(self, events: Any) -> None:
        begun = len(self.hid_events)
        await super().hid(events)
        for event in self.hid_events[begun:]:
            if (event.kind, event.phase) == ("touch", "down"):
                self.press(event.x, event.y)

    async def type(self, text: str) -> None:
        await super().type(text)
        self.writing = text

    async def mac_action(self, action: dict[str, Any]) -> dict[str, Any]:
        found = await super().mac_action(action)
        if action["kind"] == "type":
            self.writing = action["text"]
        elif "x" in action:
            self.press(action["x"], action["y"])
        return found


class Bench:
    def __init__(self, root: Path, kind: str) -> None:
        self.kind, self.app, self.udid = kind, Notes(), UDIDS[kind]
        self.pause = FakeInputPause()
        engine: dict[str, Any] = {"engine": self.app, "types_text": True}
        can = FULL_CONTROL if kind == "mac" else FULL_CONTROL - {Capability.INPUT_POINTER}
        name = "idb" if kind == "simulator" else "shown"
        connector = FakeConnector(name, capabilities=can, kinds=frozenset({kind}), **engine)  # type: ignore[arg-type]
        phones, androids = FakePhoneBackend(), FakeAndroidBackend()
        self.rig = rig = DeviceRig(
            root, phones=phones, androids=androids, **{"idb" if name == "idb" else "native": connector}
        )
        self.connector = connector
        androids.running.add(EMULATOR_UDID)
        rig.config.set(android=True, android_phones=True, real_devices=True, wda_enabled=True, mac_apps=True)
        rig.config.set(real_devices_team_id="TEAM123456")
        rig.xcrun.on("simctl", "launch", out=f"{APP}: 4242\n")
        self.runtime = Runtime.build(
            config=rig.config, state=rig.state, memory=rig.memory, policy=rig.policy, copy=rig.copy,
            registry=rig.registry, claims=rig.claims, xcrun=rig.xcrun, clock=rig.clock, sleep=self.sleep,
            pause=self.pause, platform="darwin",
        )  # fmt: skip
        self.mac = FakeMacOS(MAC)
        backends = self.runtime.manager.backends
        backends.update(physical=phones, android=androids, mac=MacBackend(self.mac.mac))
        self.control = {"physical": phones.control_for, "android": androids.control_for}.get(kind)
        rig.memory.choose(scope(), False, self.udid)
        self.driver = DeviceDriver(self.runtime, WHO)

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.advance(seconds)
        await asyncio.sleep(0)

    @property
    def instance(self) -> DeviceInstance:
        found = self.runtime.manager.instance(scope(), self.udid)
        assert found is not None
        return found

    async def play(self, text: str = FILE, **more: Any) -> FlowResult:
        player = FlowPlayer(self.driver, sleep=self.sleep, clock=self.rig.clock, **more)
        return await player.run(read_walkthrough(text))

    async def opened(self) -> DeviceDriver:
        """The driver on its device, with no app of a file's."""
        await self.driver.open(read_walkthrough("name: n\nsteps: [{see: x}]\n"), {})
        return self.driver


@pytest.mark.parametrize("kind", KINDS)
async def test_one_file_passes_on_every_kind_of_device(tmp_path: Path, kind: str) -> None:
    here = Bench(tmp_path, kind)
    result = await here.play()
    assert result.outcome == "passed", result.why
    assert here.app.notes == ["Milk"] and here.app.presses[0] == "New note"
    assert [step.state for step in result.steps] == ["passed"] * 7
    assert result.steps[0].box == (300, 80, 100, 40)
    # Let go at the end, and left on.
    assert here.instance.driver is None and here.instance.live


async def test_the_app_is_started_anew_for_each_try_and_the_picture_and_the_log_are_kept(tmp_path: Path) -> None:
    here = Bench(tmp_path, "android")
    assert here.control is not None
    here.control.lines = ["one", "two"]
    result = await here.play(
        FILE.replace("text: Milk}, {button: New note", "text: Bread}, {button: New note") + "retry: 1\n",
        patience_ms=500,
    )
    assert result.outcome == "failed" and "did not see text “Bread”" in result.why and len(result.tries) == 2
    fresh = [call for call in here.control.calls if call[0] == "launch"]
    assert fresh == [("launch", EMULATOR_UDID, APP, (), True)] * 2
    assert result.tries[0].log == ("one", "two") and result.tries[0].picture == here.app.shot.jpeg
    assert [call[0] for call in here.control.calls] == ["launch", "logs"] * 2


@pytest.mark.parametrize("kind", KINDS)
async def test_a_person_s_touch_in_the_middle_lets_go_and_nothing_more_is_done(tmp_path: Path, kind: str) -> None:
    here = Bench(tmp_path, kind)

    def a_hand(name: str) -> None:
        if name == "Save":
            here.runtime.manager.person_touched(here.instance)

    here.app.pressed = a_hand
    result = await here.play()
    assert (result.outcome, result.cause) == ("not_judged", "person") and PERSON in result.why
    assert here.app.presses == ["New note", *(["Title"] if kind != "mac" else []), "Save"], "the hand has it now"
    assert here.instance.driver is None


async def test_a_pause_the_host_keeps_ends_it_too(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    driver = await here.opened()
    here.pause.held.add(here.udid)
    with pytest.raises(FlowTrouble) as paused:
        await driver.do(FlowDeed("swipe", words="up"))
    assert paused.value.why == "person"


@pytest.mark.parametrize("kind", KINDS)
async def test_a_device_that_goes_ends_it_unjudged(tmp_path: Path, kind: str) -> None:
    here = Bench(tmp_path, kind)
    going: list[asyncio.Task[Any]] = []

    def goes(name: str) -> None:
        if name == "Save":
            going.append(asyncio.ensure_future(here.runtime.manager.let_go(here.udid)))

    here.app.pressed = goes
    result = await here.play()
    assert (result.outcome, result.cause) == ("not_judged", "gone"), result
    assert "the device went away: it is not running any more" in result.why
    await asyncio.gather(*going)
    # Asked again, there is still nothing to close or to picture, and nothing is brought up.
    await here.driver.close()
    assert await here.driver.picture() is None and here.runtime.manager.instances() == []


async def test_no_device_is_made_or_started_for_a_file(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    here.rig.memory.forget(scope(), False)
    result = await here.play()
    assert (result.outcome, result.cause, result.exit_code) == ("not_judged", "no_device", 3)
    assert here.runtime.manager.instances() == [] and not [call for call in here.rig.argv() if "create" in call]
    # Named, it is played there.
    named = DeviceDriver(here.runtime, WHO, udid=BOOTED_UDID, app=APP)
    player = FlowPlayer(named, sleep=here.sleep, clock=here.rig.clock)
    assert (await player.run(read_walkthrough(FILE.replace(f"app: {APP}\n", "")))).outcome == "passed"
    assert named.app == APP


async def test_a_device_that_is_taken_busy_or_not_allowed_is_not_played_on(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    await here.opened()
    other = Caller(scope(), key="agent-2", title="Codex")
    with pytest.raises(FlowTrouble, match="Walkthrough") as taken:
        await DeviceDriver(here.runtime, other).open(read_walkthrough(FILE), {})
    assert taken.value.why == "no_device"
    await DeviceDriver(here.runtime, other, steal=True).open(read_walkthrough(FILE), {})
    assert here.instance.driver is not None and here.instance.driver.key == "agent-2"
    here.instance.busy = "building"
    with pytest.raises(FlowTrouble, match="busy: building"):
        await here.opened()
    here.instance.busy = None
    driver = DeviceDriver(here.runtime, WHO, steal=True)
    await driver.open(read_walkthrough(FILE), {})
    here.instance.busy = "a build"
    with pytest.raises(FlowTrouble, match="busy: a build") as busy:
        await driver.look({})
    assert busy.value.why == "gone"
    here.instance.busy = None
    here.rig.policy.area = False
    with pytest.raises(FlowTrouble) as off:
        await here.opened()
    assert off.value.why == "no_device"


# -- what each deed becomes -------------------------------------------------------------------------------------------


async def seen(driver: DeviceDriver, name: str) -> FlowThing:
    return next(thing for thing in (await driver.look({})).things if thing.name == name)


async def test_each_deed_becomes_what_its_device_takes(tmp_path: Path) -> None:
    """Asked of the step the device is given, on every kind; that a device takes such a step is `core.actions`' own."""
    spot = FlowThing("button", "Save", box=(300, 80, 80, 40), key=Spot(340, 100))
    other = FlowThing("text", "Milk", key=Spot(60, 220))
    dialog = FlowThing("dialog", "Rename", box=(20, 300, 362, 200), key=Spot(201, 400, True))
    deeds: list[tuple[FlowDeed, dict[str, dict[str, Any] | None]]] = [
        (FlowDeed("press", spot), {"": {"tap": [340, 100]}}),
        (FlowDeed("press", spot, holding="Meta"), {"": {"tap": [340, 100], "modifiers": ["Meta"]}}),
        (FlowDeed("press", spot, holding="right"), {"": {"right_click": [340, 100]}}),
        (FlowDeed("press", dialog, beside=True), {"": {"tap": [201, 687]}}),
        (FlowDeed("hold", spot), {"": {"long_press": [340, 100]}}),
        (FlowDeed("hover", spot), {"": {"hover": [340, 100]}}),
        (FlowDeed("type", spot, words="Eggs"), {"": {"type": "Eggs", "into": [340, 100], "clear": True}}),
        (FlowDeed("type", words="Eggs"), {"": {"type": "Eggs"}}),
        (FlowDeed("keys", keys=("Enter", "Meta+k", "ArrowDown", "+")), {"": {"keys": "Enter Meta+k down +"}}),
        (FlowDeed("drag", spot, other), {"": {"drag": {"path": [[340, 100], [60, 220]]}}}),
        (FlowDeed("scroll_to", words="down"), {"": {"swipe": {"from": [201, 437], "direction": "up"}}}),
        (FlowDeed("swipe", other, words="left"), {"": {"swipe": {"from": [60, 220], "direction": "left"}}}),
        (FlowDeed("swipe", words="up"), {"": {"swipe": {"from": [201, 437], "direction": "up"}}}),
        (
            FlowDeed("swipe", words="back"),
            {"": {"swipe": {"from": [2, 437], "to": [321.6, 437]}}, "android": {"press": "back"}, "mac": None},
        ),
    ]
    for kind in KINDS:
        here = Bench(tmp_path / kind, kind)
        driver = await here.opened()
        for deed, steps in deeds:
            wanted = steps.get(kind, steps[""])
            if wanted is None:
                with pytest.raises(FlowTrouble, match="nothing this device does") as refused:
                    driver._step(here.instance, deed)
                assert refused.value.why == "cannot"
            else:
                assert driver._step(here.instance, deed) == wanted, (kind, deed)


async def test_there_must_be_room_beside_a_window_to_press_beside_it(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    driver = await here.opened()

    def beside(*box: float) -> Any:
        thing = FlowThing("dialog", "Rename", box=box or None, key=Spot(1, 1))  # type: ignore[arg-type]
        return driver._step(here.instance, FlowDeed("press", thing, beside=True))["tap"]

    # A sheet from below, one from above, and a panel on each side; never on the status bar.
    assert beside(0, 400, 402, 474) == [201, 230] and beside(0, 0, 402, 400) == [201, 637]
    assert beside(0, 0, 200, 874) == [301, 437] and beside(202, 0, 200, 874) == [101, 437]
    for box, why in (((0, 0, 402, 874), "leaves no room"), ((), "where Rename ends")):
        with pytest.raises(FlowTrouble, match=why):
            beside(*box)


async def test_what_was_drawn_anew_is_not_pressed_where_it_was(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    driver = await here.opened()
    button = await seen(driver, "New note")
    reads = here.app.reads
    await driver.do(FlowDeed("press", button))
    assert here.app.presses == ["New note"]
    # Pressed at once it was not looked at again; now it is, and it is gone.
    with pytest.raises(FlowTrouble, match="New note is not where it was") as moved:
        await driver.do(FlowDeed("press", button))
    assert moved.value.why == "moved" and here.app.presses == ["New note"] and here.app.reads > reads
    gone = dataclasses.replace(await seen(driver, "Title"), key=None)
    with pytest.raises(FlowTrouble, match="Title is not on the screen"):
        await driver.do(FlowDeed("press", gone))


async def test_a_link_is_opened_and_what_a_device_cannot_do_says_so(tmp_path: Path) -> None:
    here = Bench(tmp_path, "physical")
    here.driver = DeviceDriver(here.runtime, WHO, open_links=["notes"])
    driver = await here.opened()
    await driver.do(FlowDeed("open", words="notes://lists/weekend"))
    assert here.control is not None and ("openurl", PHONE_UDID, "notes://lists/weekend") in here.control.calls
    button = await seen(driver, "New note")
    for deed, why in (
        (FlowDeed("open", words="not a link"), "cannot"),
        (FlowDeed("hover", button), "cannot"),
        (FlowDeed("press", button, holding="right"), "cannot"),
    ):
        with pytest.raises(FlowTrouble) as refused:
            await driver.do(deed)
        assert refused.value.why == why, refused.value
    with pytest.raises(FlowTrouble, match="names no app") as nothing:
        await driver.relaunch()
    assert nothing.value.why == "cannot"


async def test_a_secret_is_typed_and_neither_shown_nor_said(tmp_path: Path) -> None:
    here = Bench(tmp_path, "android")
    shown: list[Any] = []
    keep = here.runtime.actions._publish
    here.runtime.actions._publish = lambda instance, event: (shown.append(event), keep(instance, event))  # type: ignore[method-assign,assign,func-returns-value]
    text = FILE.replace("Title}, text: Milk}", "Title}, text: {secret: password}}").replace(", value: Milk", "")
    result = await here.play(text, secrets=lambda name: "hunter2", patience_ms=300)
    assert here.app.notes == ["hunter2"] and "hunter2" not in f"{result} {shown}" and "•••" in str(shown)


# -- looking and judging ----------------------------------------------------------------------------------------------


async def test_the_screen_is_asked_whether_it_stands_still_once_for_each_deed(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    driver = await here.opened()
    asked: list[Any] = []
    wait = here.runtime.actions.wait
    met = [False, True, True]

    async def waits(*args: Any, **more: Any) -> Any:
        asked.append(args[-1])
        await wait(*args, **more)
        return SimpleNamespace(met=met.pop(0))

    here.runtime.actions.wait = waits  # type: ignore[method-assign]
    assert [await driver.settled() for _ in range(3)] == [False, True, True] and len(asked) == 2
    await driver.do(FlowDeed("swipe", words="up"))
    assert await driver.settled() and len(asked) == 3


async def test_a_screen_that_cannot_be_read_says_so_and_is_no_reason_to_give_up(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    driver = await here.opened()

    async def blind() -> dict[str, Any]:
        raise ConnectorError("the tree is being built")

    here.app.accessibility = blind  # type: ignore[method-assign]
    here.runtime.config.set(ocr_mode="off")  # type: ignore[attr-defined]
    with pytest.raises(FlowTrouble, match="being built") as unread:
        await driver.look({})
    assert unread.value.why == "unreadable"


def shot(*colours: str) -> Shot:
    picture = Image.new("RGB", (40, 80), colours[0])
    if len(colours) > 1:
        picture.paste(colours[1], (0, 0, 40, 40))
    out = io.BytesIO()
    picture.save(out, format="JPEG", quality=95)
    return Shot(out.getvalue(), 40, 80)


async def test_a_blank_screen_is_told_from_a_picture_and_from_words(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    driver = await here.opened()
    assert (await driver.check("not-blank", {})).ok is True
    here.app.document = {"elements": []}
    here.app.on_screen = lambda: []  # type: ignore[method-assign]
    here.runtime.config.set(ocr_mode="off")  # type: ignore[attr-defined]
    here.app.shot = shot("white", "black")
    assert (await driver.check("not-blank", {})).ok is True
    here.app.shot = shot("white")
    blank = await driver.check("not-blank", {})
    assert blank.ok is False and blank.said == "the screen is blank"
    here.instance.capabilities = here.instance.capabilities - {Capability.SCREENSHOT}
    assert (await driver.check("not-blank", {})).ok is None


async def test_a_crash_since_it_was_opened_breaks_its_rule_and_an_older_one_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = Bench(tmp_path, "simulator")
    driver = await here.opened()
    crashes: list[dict[str, Any]] = [{"at": driver._opened_wall - 60, "app": "Notes", "ended": "SIGABRT"}]
    asked: list[dict[str, Any]] = []

    async def app(action: str, **more: Any) -> dict[str, Any]:
        asked.append({"action": action, **more})
        return {"crashes": crashes}

    monkeypatch.setattr(driver, "_app", app)
    assert (await driver.check("no-crash", {})).ok is True
    crashes.append({"at": driver._opened_wall + 1, "app": "Notes", "ended": "SIGSEGV"})
    driver.app = APP
    judged = await driver.check("no-crash", {})
    assert judged.ok is False and judged.said == "Notes crashed: SIGSEGV"
    assert "bundle_id" not in asked[0] and asked[1]["bundle_id"] == APP
    with pytest.raises(FlowTrouble, match="nothing this driver knows"):
        await driver.check("no-such-rule", {})


async def test_what_it_can_is_what_its_device_can_and_before_that_whatever_one_may(tmp_path: Path) -> None:
    unknown = Bench(tmp_path / "none", "simulator").driver.can
    assert {"press", "hover", "no-crash", "not-blank", "picture", "log", "relaunch"} <= set(unknown)
    for kind, more in (("simulator", {"no-crash"}), ("physical", set()), ("android", set()), ("mac", {"hover"})):
        here = Bench(tmp_path / kind, kind)
        assert {"no-crash", "hover"} & set((await here.opened()).can) == more
    # What is asked for beyond that is not judged, and said before anything is done.
    here = Bench(tmp_path / "last", "simulator")
    result = await here.play(f"{FILE}needs: {{appearance: dark}}\n")
    assert (result.outcome, result.cause) == ("not_judged", "cannot") and "appearance" in result.why
    assert here.app.presses == []


async def test_a_picture_and_a_log_that_fail_change_nothing(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    assert await here.driver.log() == () and await here.driver.picture() is None
    driver = await here.opened()

    async def broken(**more: Any) -> Shot:
        raise ConnectorError("no picture")

    here.app.screenshot = broken  # type: ignore[method-assign]
    with pytest.raises(FlowTrouble, match="no picture"):
        await driver.picture()
    assert await driver.settled() is False, "nobody can tell, so it is asked again while there is time"

    async def refuses(*args: Any, **more: Any) -> Any:
        raise ActionError("agents are paused", "person")

    here.runtime.actions.wait = refuses  # type: ignore[method-assign]
    with pytest.raises(FlowTrouble) as paused:
        await driver.settled()
    assert paused.value.why == "person"


# -- whose device it is -----------------------------------------------------------------------------------------------

OTHER = Caller(scope(), key="agent-9", title="Agent nine")
TAP = {"steps": [{"tap": [10, 10]}], "snapshot": "none"}


@pytest.mark.parametrize("kind", KINDS)
async def test_a_device_taken_in_the_middle_ends_it_before_the_next_thing_is_done(tmp_path: Path, kind: str) -> None:
    here = Bench(tmp_path, kind)

    def takes(name: str) -> None:
        if name == "New note":
            with pytest.raises(Held):
                here.runtime.drivers.take(OTHER, here.instance, exclusive=True, steal=False)
            here.runtime.drivers.take(OTHER, here.instance, exclusive=True, steal=True)

    here.app.pressed = takes
    result = await here.play()
    assert (result.outcome, result.cause) == ("not_judged", "gone") and "Agent nine took the device" in result.why
    assert here.app.presses == ["New note"]
    # What the other holds is not let go at the end.
    assert here.instance.driver is not None and here.instance.driver.key == "agent-9"


async def test_a_device_taken_while_a_step_waits_its_turn_is_not_touched(tmp_path: Path) -> None:
    for how in ("taken", "a hand", "let go"):
        here = Bench(tmp_path / how, "simulator")
        driver = await here.opened()
        button = await seen(driver, "New note")
        await here.instance.input_lock.acquire()
        doing = asyncio.create_task(driver.do(FlowDeed("press", button)))
        for _ in range(5):
            await asyncio.sleep(0)
        if how == "taken":
            here.runtime.drivers.take(OTHER, here.instance, exclusive=True, steal=True)
        elif how == "a hand":
            here.rig.clock.advance(0.1)
            here.runtime.manager.person_touched(here.instance)
        else:
            here.runtime.let_go(WHO.key)
        here.instance.input_lock.release()
        with pytest.raises(FlowTrouble) as lost:
            await doing
        assert lost.value.why == ("person" if how == "a hand" else "gone"), how
        assert here.app.presses == [] and here.app.hid_events == []


async def test_a_mac_app_started_anew_is_still_held_and_who_took_it_meanwhile_keeps_it(tmp_path: Path) -> None:
    here = Bench(tmp_path, "mac")
    held: list[Any] = []
    ensure = here.runtime.manager.ensure

    async def between(*args: Any, **more: Any) -> DeviceInstance:
        instance = await ensure(*args, **more)
        if held:
            here.runtime.drivers.take(OTHER, instance, exclusive=True, steal=True)
        return instance

    here.runtime.manager.ensure = between  # type: ignore[method-assign]
    here.app.pressed = lambda name: held.append(here.instance.driver)
    result = await here.play()
    # The first press was on an app started anew, and still its own; with the restart after it another took the app.
    assert held and held[0] is not None and held[0].key == WHO.key and held[0].sole
    assert (result.outcome, result.cause) == ("not_judged", "gone") and "Agent nine took" in result.why
    assert here.instance.driver is not None and here.instance.driver.key == "agent-9"


async def test_an_agent_keeps_its_mac_app_over_a_start_and_a_hand_on_it_is_not_forgotten(tmp_path: Path) -> None:
    here = Bench(tmp_path, "mac")
    await here.runtime.call(OTHER, "sim_app", {"action": "launch", "bundle_id": APP})
    first = here.instance
    here.runtime.manager.person_touched(first)
    await here.runtime.call(OTHER, "sim_app", {"action": "launch", "bundle_id": APP, "relaunch": True})
    assert here.instance is not first and here.instance.driver is first.driver is not None
    assert here.instance.person_touch_at == first.person_touch_at


async def test_only_one_walkthrough_of_a_caller_plays_on_a_device(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    first = await here.opened()
    second = DeviceDriver(here.runtime, WHO)
    began = await asyncio.gather(
        *(second.open(read_walkthrough(FILE), {}), here.runtime.call(WHO, "sim_act", TAP)), return_exceptions=True
    )
    assert isinstance(began[0], FlowTrouble) and "a walkthrough of yours plays on" in str(began[0])
    assert isinstance(began[1], dict) and began[1]["isError"], "nor is it touched by a call of its own"
    await second.close()
    assert here.instance.driver is not None and here.instance.driver.sole, "what the first holds stays"
    await first.look({})
    # With steal the second has it, and the first ends.
    taking = DeviceDriver(here.runtime, WHO, steal=True)
    await taking.open(read_walkthrough(FILE), {})
    with pytest.raises(FlowTrouble, match="Walkthrough took the device"):
        await first.look({})
    await first.close()
    await taking.look({})
    await taking.close()
    assert here.instance.driver is None


async def test_two_begun_at_the_same_moment_are_one(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    drivers = [DeviceDriver(here.runtime, Caller(scope(), key=f"run-{at}", title=f"Run {at}")) for at in (1, 1, 2, 3)]
    file = read_walkthrough("name: n\nsteps: [{see: x}]\n")
    began = await asyncio.gather(*(driver.open(file, {}) for driver in drivers), return_exceptions=True)
    assert [type(one) for one in began].count(FlowTrouble) == 3 and began.count(None) == 1
    for driver, one in zip(drivers, began, strict=True):
        if one is not None:
            await driver.close()
    assert here.instance.driver is not None
    await drivers[began.index(None)].close()
    assert here.instance.driver is None


async def test_a_device_another_live_agent_works_on_is_refused_as_a_tool_is_there(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    here.rig.config.set(device_selection="agent", device_exclusive="all")
    await here.runtime.call(OTHER, "sim_snapshot", {})
    here.driver = DeviceDriver(here.runtime, WHO, udid=here.udid)
    refused = await here.play()
    assert (refused.outcome, refused.cause) == ("not_judged", "no_device") and "in use by Agent nine" in refused.why
    here.rig.config.set(device_exclusive="off")
    assert (await here.play()).outcome == "passed", "where devices are shared freely it is shared"
    here.rig.config.set(device_exclusive="all")
    here.app.notes.clear()
    here.driver = DeviceDriver(here.runtime, WHO, udid=here.udid, steal=True)
    assert (await here.play()).outcome == "passed"
    # Played, it leaves no agent of its own on the device: the others go on.
    third = Caller(scope(), key="agent-3", title="Third")
    here.rig.clock.advance(3600)
    assert not (await here.runtime.call(third, "sim_act", TAP))["isError"]


async def test_a_device_that_is_switched_off_stays_off(tmp_path: Path) -> None:
    here = Bench(tmp_path, "android")
    backend = here.runtime.manager.backends["android"]
    assert isinstance(backend, FakeAndroidBackend)
    backend.running.clear()
    result = await here.play()
    assert (result.outcome, result.cause, result.exit_code) == ("not_judged", "no_device", 3)
    assert "Pixel 9 is switched off, and playing a file starts no device" in result.why
    assert here.runtime.manager.instances() == [] and backend.prepared == []


async def test_what_is_kept_at_the_end_starts_no_device_that_was_stopped(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    picture = here.driver.picture

    async def stopped() -> bytes | None:
        found = await picture()
        await here.runtime.manager.stop(scope(), shutdown_device=True)
        return found

    here.driver.picture = stopped  # type: ignore[method-assign]
    result = await here.play(FILE.replace("value: Milk", "value: Honey"), patience_ms=100)
    assert result.outcome == "failed" and result.tries[0].log == ()
    assert here.runtime.manager.instances() == []
    ended = Bench(tmp_path / "ended", "simulator")
    driver = await ended.opened()
    for state in ("stopped", "failed"):
        ended.instance.state = state
        with pytest.raises(FlowTrouble, match="is not running"):
            await driver.log()
        assert ended.instance.state == state


@pytest.mark.parametrize(
    "step", ["hold: { button: New note }", "drag: { from: { text: Notes }, to: { button: New note } }"]
)
async def test_given_up_with_a_finger_down_it_goes_up(tmp_path: Path, step: str) -> None:
    here = Bench(tmp_path, "simulator")
    down, sleep = asyncio.Event(), here.sleep

    async def stuck(seconds: float) -> None:
        if here.app.hid_events:
            down.set()
            await asyncio.Event().wait()
        await sleep(seconds)

    here.runtime.actions._sleep = stuck
    here.app.on_screen = lambda: [  # type: ignore[method-assign]
        node("StaticText", "Notes", 300), node("Button", "New note", 80, x=300, w=100),
    ]  # fmt: skip
    playing = asyncio.create_task(here.play(f"name: n\napp: {APP}\nsteps:\n  - {step}\n"))
    await asyncio.wait_for(down.wait(), 5)
    playing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await playing
    assert [event.phase for event in here.app.hid_events][-1] == "up" and here.instance.driver is None


async def test_a_device_played_on_is_not_ended_as_idle_nor_for_room(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    driver = await here.opened()
    here.rig.clock.advance(3 * 3600)
    assert await here.runtime.manager.reap() == [] and (await driver.look({})).things
    here.rig.config.set(max_booted=1)
    with pytest.raises(SimulatorUnavailable):
        await here.runtime.manager.ensure(scope("tp-2"), "3AEF58CA-1341-4C5D-A09A-EEB4CCDA8BD5")
    assert (await driver.look({})).things
    await driver.close()
    here.rig.clock.advance(3 * 3600)
    assert await here.runtime.manager.reap() == [here.udid]


async def test_a_device_whose_state_nobody_can_tell_is_asked_for_and_says_what_is_wrong(tmp_path: Path) -> None:
    here = Bench(tmp_path, "android")
    manager = here.runtime.manager

    async def unknown(udid: str, config: Any) -> None:
        raise DeviceControlError("adb does not answer")

    manager.backends["android"].lookup = unknown  # type: ignore[method-assign]
    assert await manager.switched_off(scope()) is None
    assert (await here.play()).outcome == "passed", "what brings it up says what is wrong, if anything is"
    here.rig.memory.forget(scope("tp-3"), False)
    assert await manager.switched_off(scope("tp-3")) is None, "none is chosen"


# -- a hold that ends when it must, and not before ---------------------------------------------------------------------

TWO = Scope("two", "standalone", "two")
OF_TWO = Caller(TWO, key="agent-two", title="Agent of two")


def at_look(here: Bench, number: int, then: Callable[[], Any]) -> None:
    """Do something as the walkthrough looks for the time of this number."""
    look, looks = here.driver.look, itertools.count(1)

    async def looked(host: Any) -> Any:
        if next(looks) == number:
            found = then()
            if inspect.isawaitable(found):
                await found
        return await look(host)

    here.driver.look = looked  # type: ignore[method-assign]


@pytest.mark.parametrize("kind", ["simulator", "android", "physical"])
async def test_a_shared_device_its_own_scope_leaves_in_the_middle_is_let_go(tmp_path: Path, kind: str) -> None:
    here = Bench(tmp_path, kind)
    here.rig.memory.choose(TWO, False, here.udid)
    manager = here.runtime.manager
    for one in (scope(), TWO):
        shared = await manager.ensure(one, here.udid)
        assert shared.task is not None
        await shared.task
    assert len(shared.scopes) == 2
    at_look(here, 3, lambda: manager.stop(scope()))
    result = await here.play()
    assert (result.outcome, result.cause) == ("not_judged", "gone")
    assert manager.running(here.udid) is shared and shared.driver is None
    checked = await here.runtime.press(TWO, "sim_motion", {"steps": TAP["steps"]}, udid=here.udid)
    assert "try again once it has done its step" not in str(checked)
    assert not (await here.runtime.call(OF_TWO, "sim_act", TAP))["isError"]
    here.rig.clock.advance(3 * 3600)
    assert await manager.reap() == [here.udid], "and it is ended as idle, as any other"


async def test_a_hand_on_the_device_frees_it_at_once_also_while_it_is_held_still(tmp_path: Path) -> None:
    for how in ("a touch", "a tool", "a long check"):
        here = Bench(tmp_path / how, "simulator")
        player = FlowPlayer(here.driver, sleep=here.sleep, clock=here.rig.clock)
        paused = asyncio.Event()
        at_look(here, 3, player.pause)
        playing = asyncio.create_task(
            player.run(
                read_walkthrough(FILE), told=lambda event, paused=paused: event.kind == "paused" and paused.set()
            )
        )
        await asyncio.wait_for(paused.wait(), 5)
        assert (await here.runtime.call(OTHER, "sim_act", TAP))["isError"], "held still, it is still its own"
        here.rig.clock.advance(1)
        if how == "a touch":
            here.runtime.manager.person_touched(here.instance)
        else:
            tool, asked = ("sim_act", TAP) if how == "a tool" else ("sim_motion", {"steps": TAP["steps"]})
            assert "try again once" not in str(await here.runtime.press(scope(), tool, dict(asked)))
        assert here.instance.driver is None, how
        here.rig.clock.advance(60)
        assert not (await here.runtime.call(OTHER, "sim_act", TAP))["isError"]
        done = list(here.app.presses)
        player.go_on()
        result = await playing
        assert (result.outcome, result.cause) == ("not_judged", "person"), how
        assert here.app.presses == done and here.instance.driver is not None, "the other agent keeps it"


@pytest.mark.parametrize("mode", ["all", "real_devices", "off"])
async def test_another_agent_takes_it_only_with_steal_however_devices_are_shared(tmp_path: Path, mode: str) -> None:
    here = Bench(tmp_path, "simulator")
    here.rig.config.set(device_exclusive=mode, device_selection="agent")
    choose = {"action": "choose", "udid": here.udid}
    said: list[str] = []

    async def meddles() -> None:
        for name, asked in (("sim_device", choose), ("sim_act", TAP)):
            answer = await here.runtime.call(OTHER, name, asked)
            assert answer["isError"], name
            said.append(answer["content"][0]["text"])

    here.driver = DeviceDriver(here.runtime, WHO, udid=here.udid)
    at_look(here, 3, meddles)
    assert (await here.play()).outcome == "passed"
    assert len(said) == 2 and all("Walkthrough" in one and "plays a walkthrough on it" in one for one in said)
    here.app.notes.clear()
    at_look(here, 3, lambda: here.runtime.call(OTHER, "sim_device", {**choose, "steal": True}))
    taken = await here.play()
    assert (taken.outcome, taken.cause) == ("not_judged", "gone") and "Agent nine took" in taken.why


async def test_an_older_call_of_its_agent_that_ends_meanwhile_does_not_end_the_hold(tmp_path: Path) -> None:
    here = Bench(tmp_path, "simulator")
    instance = await here.runtime.manager.ensure(scope(), here.udid)
    here.runtime.drivers.take(WHO, instance, exclusive=True, steal=False)
    driver = await here.opened()
    here.runtime.drivers.done(WHO, instance)
    here.rig.clock.advance(3600)
    assert (await here.runtime.call(OTHER, "sim_act", TAP))["isError"]
    assert (await driver.look({})).things
    await driver.close()
    assert not (await here.runtime.call(OTHER, "sim_act", TAP))["isError"]


# -- what a file needs -------------------------------------------------------------------------------------------------

NEEDY = f"""
name: A note is kept
app: {APP}
needs: {{ state: clean, permissions: {{ camera: refuse }}, language: de, region: AT, appearance: dark, place: "1, 2" }}
steps:
  - press: {{button: New note}}
    see: {{field: Title}}
"""


class Needy(Bench):
    """A simulator whose app has something of its own on the disk."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch, **more: Any) -> None:
        super().__init__(root / "rig", "simulator")
        monkeypatch.setenv(DEVICES_DIR_ENV, str(root))
        self.home = root / BOOTED_UDID / "data" / "Containers" / "Data" / "Application" / "A1"
        self.home.mkdir(parents=True)
        (self.home / "note.txt").write_text("Milk")
        self.look = "light"
        self.seen: list[tuple[bool, str]] = []
        xcrun = self.rig.xcrun
        for quiet in ("spawn", "privacy", "location", "terminate", "push", "addmedia"):
            xcrun.on("simctl", quiet)
        xcrun.on("simctl", "get_app_container", then=self.container)
        xcrun.on("simctl", "ui", then=self.ui)
        xcrun.on("simctl", "launch", then=self.launched)
        self.driver = DeviceDriver(self.runtime, WHO, app=APP, **more)

    def container(self, args: tuple[str, ...]) -> XcrunResult:
        return XcrunResult(0, f"{self.home}\n" if args[-1] == "data" else "", "", b"")

    def ui(self, args: tuple[str, ...]) -> XcrunResult:
        if args[3:] == ("appearance", "dark") or args[3:] == ("appearance", "light"):
            self.look = args[4]
        return XcrunResult(0, self.look if args[3] == "appearance" else "large", "", b"")

    def launched(self, args: tuple[str, ...]) -> XcrunResult:
        """What the app finds as it starts: whether its own things are there, and the look."""
        self.seen.append(((self.home / "note.txt").exists(), self.look))
        return XcrunResult(0, f"{APP}: 4242\n", "", b"")

    def is_as_it_was(self) -> bool:
        return (
            (self.home / "note.txt").read_text() == "Milk"
            and self.look == "light"
            and self.runtime.manager.conditions.left(BOOTED_UDID) == {}
            and self.driver.left == ()
        )

    def calls(self, word: str) -> list[tuple[str, ...]]:
        return [call.args[3:] for call in self.rig.xcrun.calls if call.args[:2] == ("simctl", word)]


async def test_what_a_file_needs_is_there_as_the_app_starts_and_gone_afterwards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = Needy(tmp_path, monkeypatch)
    result = await here.play(NEEDY)
    assert result.outcome == "passed", result.why
    assert here.seen == [(False, "dark")] and here.is_as_it_was()
    [launch] = [call.args for call in here.rig.xcrun.calls if call.args[:2] == ("simctl", "launch")]
    assert launch[-5:] == (APP, "-AppleLanguages", "(de)", "-AppleLocale", "de_AT")
    assert here.calls("location") == [("set", "1.000000,2.000000"), ("clear",)]
    assert here.instance.driver is None and here.instance.appearance == "light", "whoever watches is told"


async def test_it_is_put_back_after_a_failure_too_and_each_try_begins_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = Needy(tmp_path, monkeypatch)
    # The app writes as it is played.
    here.app.pressed = lambda name: (here.home / "note.txt").write_text("from the walkthrough")
    result = await here.play(NEEDY.replace("Title", "Nothing") + "retry: 1\n", patience_ms=300)
    assert result.outcome == "failed" and len(result.tries) == 2
    assert here.seen == [(False, "dark")] * 2 and here.is_as_it_was()


async def test_it_is_put_back_when_a_person_takes_over_and_when_it_is_given_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = Needy(tmp_path, monkeypatch)
    here.app.pressed = lambda name: here.runtime.manager.person_touched(here.instance)
    result = await here.play(NEEDY)
    assert (result.outcome, result.cause) == ("not_judged", "person") and here.is_as_it_was()
    here, pressed = Needy(tmp_path / "again", monkeypatch), asyncio.Event()
    here.app.pressed = lambda name: pressed.set()
    playing = asyncio.create_task(here.play(NEEDY.replace("Title", "Nothing")))
    await asyncio.wait([playing, asyncio.create_task(pressed.wait())], return_when="FIRST_COMPLETED")
    assert not playing.done(), playing.result().why
    assert not (here.home / "note.txt").exists()
    playing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await playing
    assert here.is_as_it_was() and here.instance.driver is None


async def test_what_cannot_be_arranged_is_not_judged_with_why_and_never_the_app_s_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = Needy(tmp_path, monkeypatch)
    for needs, why in (
        ("network: slow", "network; no way to cut or slow the network of one device is proved to work"),
        ("push: Kim answered", "push: no tool can take it back from a simulator afterwards"),
        ("permissions: { notifications: allow }", "no tool can answer for notifications on a simulator"),
    ):
        result = await here.play(f"name: n\nneeds: {{ {needs} }}\nsteps: [{{ see: x }}]\n")
        assert (result.outcome, result.cause) == ("not_judged", "cannot") and why in result.why
    here.rig.xcrun.on("simctl", "privacy", rc=1, err="Operation not permitted")
    result = await here.play(NEEDY)
    assert result.outcome == "not_judged" and "Operation not permitted" in result.why
    assert here.seen == [], "nothing was started"
    # What was refused could not be put back either: it is said, and stays written down.
    assert here.driver.left == (f"permissions {APP}",) and (here.home / "note.txt").read_text() == "Milk"
    here.rig.xcrun.on("simctl", "privacy")
    assert (await here.play(NEEDY)).outcome == "passed" and here.is_as_it_was()


async def test_a_message_comes_once_the_app_runs_and_pictures_once_for_all_tries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "cat.jpg").write_bytes(b"cat")
    here = Needy(tmp_path, monkeypatch, files=needs_beside(tmp_path / "a.yaml"), may_stay=True)
    text = NEEDY.replace("state: clean", "state: keep, push: Kim answered, photos: cat.jpg").replace("Title", "Nothing")
    result = await here.play(text + "retry: 1\n", patience_ms=300)
    assert result.outcome == "failed" and len(result.tries) == 2
    order = [call.args[1] for call in here.rig.xcrun.calls if call.args[1] in ("addmedia", "launch", "push")]
    assert order == ["addmedia", "launch", "push", "launch", "push"] and here.is_as_it_was()


async def test_a_device_somebody_else_works_on_is_not_touched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    here = Needy(tmp_path, monkeypatch)
    await here.driver.open(read_walkthrough(NEEDY), {})
    other = DeviceDriver(here.runtime, Caller(scope(), key="run-2", title="Another"), app=APP)
    with pytest.raises(FlowTrouble) as held:
        await other.open(read_walkthrough(NEEDY), {})
    await other.close()
    assert held.value.why == "no_device" and not (here.home / "note.txt").exists(), "what is theirs stays arranged"
    await here.driver.close()
    assert here.is_as_it_was()


async def test_a_state_is_kept_through_the_driver_for_files_that_need_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = Needy(tmp_path, monkeypatch)
    await here.driver.keep_state("signed in")
    assert here.instance.driver is None
    (here.home / "note.txt").unlink()
    result = await here.play(NEEDY.replace("state: clean", "state: signed in"))
    assert result.outcome == "passed", result.why
    assert here.seen == [(True, "dark")] and not (here.home / "note.txt").exists()
    with pytest.raises(FlowTrouble, match="cannot be the name"):
        await here.driver.keep_state("clean")
    assert here.instance.driver is None
    with pytest.raises(FlowTrouble, match="given no app"):
        await DeviceDriver(here.runtime, WHO).keep_state("x")


LINKS = (
    "tel:+431234567",
    "sms:+431234567",
    "facetime:a@example.com",
    "shortcuts://run-shortcut?name=x",
    "ITMS-services://?x",
    "mailto:a@example.com",
    "upi://pay?pa=a",
    "whatsapp://send?phone=1",
    "market://details?id=a",
    "notes://new",
    "one-nobody-has-heard-of:1",
)


@pytest.mark.parametrize("kind", ["physical", "simulator"])
@pytest.mark.parametrize("link", LINKS)
async def test_a_link_that_reaches_somebody_is_opened_on_a_phone_only_with_a_yes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str, link: str
) -> None:
    bench = Bench(tmp_path, kind)
    opened: list[str] = []

    async def app(action: str, **more: Any) -> dict[str, Any]:
        opened.append(more["url"])
        return {}

    monkeypatch.setattr(bench.driver, "_app", app)
    text = f"name: n\nsteps:\n  - open: '{link}'\n"
    refused = await bench.play(text)
    if kind == "simulator":
        assert refused.outcome == "passed" and opened == [link]
        return
    kind = link.split(":")[0].lower()
    assert refused.outcome == "not_judged" and f"must say that it may open {kind}" in refused.why and not opened
    # The yes to one kind is none to another.
    for named, outcome in ((["other"], "not_judged"), ([f"{kind}:"], "passed")):
        bench.driver = DeviceDriver(bench.runtime, WHO, open_links=named)
        monkeypatch.setattr(bench.driver, "_app", app)
        assert (await bench.play(text)).outcome == outcome
    assert opened == [link]


async def test_only_web_addresses_are_free_on_a_phone_and_a_mac_app_is_a_real_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for kind in ("physical", "mac"):
        bench = Bench(tmp_path / kind, kind)
        await bench.opened()
        for link in ("https://example.com", "HTTP://example.com"):
            bench.driver._may_open(bench.instance, link)
        for link in ("facetime:a@example.com", "notes://new", " tel:1", "example.com"):
            with pytest.raises(FlowTrouble, match="real device"):
                bench.driver._may_open(bench.instance, link)
    phone = SimpleNamespace(kind="android", udid="adb-R5CT1", name="Pixel 9")
    with pytest.raises(FlowTrouble, match="intent: links"):
        bench.driver._may_open(phone, "intent:#Intent;end")  # type: ignore[arg-type]
    phone.udid = EMULATOR_UDID
    bench.driver._may_open(phone, "tel:1")  # type: ignore[arg-type]


def test_the_kinds_of_links_are_named_in_a_list() -> None:
    assert link_kinds(["Notes", "tel:", "x-app://"]) == {"notes", "tel", "x-app"} and link_kinds(()) == frozenset()
    for wrong in ("tel", True, None, ["tel:1"], ["1x"], [""], [3]):
        with pytest.raises(ValueError, match="a list of kinds of links"):
            link_kinds(wrong)


AT = "2026-12-28 10:00:0{}.000 E  Notes[412:9c1] [com.example.notes:sync] {}"


async def test_only_an_error_written_since_it_was_opened_breaks_the_rule_of_the_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = Bench(tmp_path, "simulator")
    lines, broken = [AT.format(1, "before")], [False]

    class Log:
        def __getattr__(self, name: str) -> Any:
            return getattr(real, name)

        async def logs(self, udid: str, *, since_s: int, bundle_id: str | None) -> list[str]:
            assert bundle_id == APP
            if broken[0]:
                raise DeviceControlError("no log")
            return list(lines)

    await bench.opened()
    manager = bench.runtime.manager
    real = manager.control(bench.instance)
    await bench.driver.close()
    monkeypatch.setattr(manager, "control", lambda instance: Log())
    walkthrough = read_walkthrough(f"name: n\napp: {APP}\nalways: no-error-in-log\nsteps: [{{see: x}}]\n")
    await bench.driver.open(walkthrough, {})
    assert (await bench.driver.check("no-error-in-log", {})).ok
    lines += [AT.format(2, "could not save"), AT.format(3, "again")]
    judged = await bench.driver.check("no-error-in-log", {})
    assert judged.ok is False and "could not save, and 1 more" in judged.said
    # It was said once, and is not new again.
    assert (await bench.driver.check("no-error-in-log", {})).ok
    broken[0] = True
    assert (await bench.driver.check("no-error-in-log", {})).ok is None
    await bench.driver.close()
    with pytest.raises(FlowTrouble, match="log could not be read"):
        await bench.driver.open(walkthrough, {})
    bench.driver.app = ""
    broken[0] = False
    assert (await bench.driver.check("no-error-in-log", {})).ok is None


def finding(kind: str, severity: str = "warning", **measured: Any) -> Finding:
    return Finding(kind, severity, "e1", "Save", "said", None, measured)


async def test_what_is_laid_out_badly_breaks_its_rule_and_a_list_that_scrolls_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = Bench(tmp_path, "simulator")
    driver = await bench.opened()
    found: list[Finding] = []

    async def audited(ctx: object, instance: object) -> Audited:
        if not found:
            raise ActionError("the screen cannot be read", code="unreadable")
        return Audited(found, [], 44)

    monkeypatch.setattr(driving, "audit", audited)
    assert (await driver.check("no-layout-fault", {})).ok is None
    sound = [
        finding("unlabeled"),
        finding("covered", covered_by="tab bar"),
        finding("off_screen", past={"left": 0.0, "right": 0.0, "bottom": 40.0}),
        finding("off_screen", "info", past={"left": 900.0, "right": 0.0}),
    ]
    found += sound
    assert (await driver.check("no-layout-fault", {})).ok
    for wrong in (
        finding("small_target"),
        finding("covered", covered_by="button “Close”"),
        finding("off_screen", past={"left": 0.0, "right": 12.0}),
        finding("clamped_text", "error"),
    ):
        found[:] = [*sound, wrong, wrong]
        judged = await driver.check("no-layout-fault", {})
        assert judged.ok is False and judged.said == "Save is laid out badly: said, and 1 more", wrong


async def test_an_app_that_no_longer_answers_is_stuck(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bench = Bench(tmp_path, "simulator")
    driver = await bench.opened()
    assert (await driver.check("not-stuck", {})).ok
    monkeypatch.setattr(driving, "ANSWERS_S", 0.01)

    async def never(instance: object) -> tuple[FlowThing, ...]:
        await asyncio.sleep(60)
        return ()

    async def unreadable(instance: object) -> tuple[FlowThing, ...]:
        raise FlowTrouble("nothing can be read", "unreadable")

    async def dialog(instance: object) -> tuple[FlowThing, ...]:
        return (FlowThing("button", "Warten", id="android:id/aerr_wait"),)

    for look, ok, said in (
        (never, False, "within"),
        (unreadable, None, "nobody can tell"),
        (dialog, False, "does not"),
    ):
        monkeypatch.setattr(driver, "_look", look)
        judged = await driver.check("not-stuck", {})
        assert judged.ok is ok and said in judged.said
