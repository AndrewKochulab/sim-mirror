# SPDX-License-Identifier: Apache-2.0
"""SimMirror's own driver: one file played on the fake of each kind of device, a person's hand in the middle, a device
that goes, and what each deed becomes on each kind."""

from __future__ import annotations

import asyncio
import dataclasses
import io
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image
from tests.unit.core.test_actions_named import node

from sim_mirror.connectors.base import Capability, ConnectorError, Shot
from sim_mirror.core.actions import ActionError
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.mac_backend import MacBackend
from sim_mirror.core.runtime import Runtime
from sim_mirror.core.things import Spot
from sim_mirror.flows.device_driver import PERSON, DeviceDriver
from sim_mirror.flows.driver import FlowDeed, FlowThing, FlowTrouble
from sim_mirror.flows.player import FlowPlayer, FlowResult
from sim_mirror.flows.read import read_walkthrough
from sim_mirror.platform.macos import MacApp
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
        rig.config.set(android=True, android_phones=True, real_devices=True, wda_enabled=True, mac_apps=True)
        rig.config.set(real_devices_team_id="TEAM123456")
        rig.xcrun.on("simctl", "launch", out=f"{APP}: 4242\n")
        self.runtime = Runtime.build(
            config=rig.config, state=rig.state, memory=rig.memory, policy=rig.policy, copy=rig.copy,
            registry=rig.registry, claims=rig.claims, xcrun=rig.xcrun, clock=rig.clock, sleep=self.sleep,
            pause=self.pause,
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
    driver = await here.opened()
    await driver.do(FlowDeed("open", words="notes://lists/weekend"))
    assert here.control is not None and ("openurl", PHONE_UDID, "notes://lists/weekend") in here.control.calls
    button = await seen(driver, "New note")
    for deed, why in (
        (FlowDeed("open", words="not a link"), "failed"),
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
        await driver.check("not-stuck", {})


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
