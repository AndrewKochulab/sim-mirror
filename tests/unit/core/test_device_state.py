# SPDX-License-Identifier: Apache-2.0
"""The pieces of a device's state report: the app in front and an alert as a reader's document says them, what a
baseline keeps and compares, a baseline file that cannot be read, and the keys `reset` cannot or does not put back."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from sim_mirror.connectors.base import Capability
from sim_mirror.core import device_state
from sim_mirror.core.actions import ActionError
from sim_mirror.core.control import DisplayState, InstalledApp, ProbedState
from sim_mirror.core.device_state import (
    HOME_SCREEN,
    NO_LOCATION,
    OWN_STATUS_BAR,
    Baselines,
    DeviceState,
    reset,
)
from sim_mirror.perception.model import Modal, ScreenTree
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.seams import Caller
from sim_mirror.testing.rig import scope

CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude")


class Names:
    """A device's tool that names each installed app, and cannot read one."""

    async def app_info(self, udid: str, bundle_id: str) -> InstalledApp | None:
        if bundle_id == "com.example.Broken":
            raise DeviceControlError("unreadable")
        if bundle_id == "com.example.Gone":
            return None
        return InstalledApp(bundle_id, bundle_id.rsplit(".", 1)[-1], "1", "/x")


def root(**fields: Any) -> dict[str, Any]:
    return {"elements": [{"type": "Window"}, {"type": "Application", **fields}]}


async def test_the_app_in_front_is_its_tools_word_else_the_screens_root_by_pid_or_by_name() -> None:
    running = {41: "com.example.Notes", 42: "com.example.Mail", 43: "com.example.Broken", 44: "com.example.Gone"}
    probed = ProbedState(running=running)
    front = device_state._front_app
    assert await front(Names(), "u", ProbedState(front_app="com.example.Told"), None) == "com.example.Told"
    assert (await front(Names(), "u", probed, None)).startswith("unknown")
    assert (await front(Names(), "u", probed, {"elements": [{"type": "Window"}, "odd"]})).startswith("unknown")
    assert await front(Names(), "u", probed, root(pid=42, label="Mail")) == "com.example.Mail"
    assert await front(Names(), "u", probed, root(pid=99)) == HOME_SCREEN
    assert await front(Names(), "u", probed, root(pid=True, label=" ")) == HOME_SCREEN
    assert await front(Names(), "u", probed, root(label="Notes")) == "com.example.Notes"
    assert await front(Names(), "u", probed, root(label="Photos")) == "Photos (its name on screen)"


def test_a_system_alert_is_a_nameless_root_of_texts_and_buttons_only() -> None:
    alert = device_state._system_alert
    texts = [{"type": "StaticText", "label": "Allow?"}, {"type": "Button", "label": "OK"}, "odd"]
    assert alert(root(label="", children=texts)) == "a system alert: Allow? (buttons: OK)"
    assert alert(root(children=[{"type": "Button", "label": "OK"}])) == "a system alert: a system alert (buttons: OK)"
    assert alert(root(label="Settings", children=texts)) is None
    assert alert(root(children=[])) is None
    assert alert(root(children=[{"type": "StaticText", "label": "x"}])) is None
    assert alert(root(children=[{"type": "Button"}, {"type": "Image"}])) is None
    assert alert({"elements": ["odd"]}) is None
    tree = ScreenTree()
    assert device_state._alert(ProbedState(system_alert="a dialog"), None, None) == "a dialog"
    assert device_state._alert(ProbedState(), None, None) == "unknown (the screen was not read)"
    assert (
        device_state._alert(ProbedState(), ScreenTree(modal=Modal("Delete?")), None) == "an alert: Delete? is in front"
    )
    assert device_state._alert(ProbedState(), ScreenTree(modal=Modal("")), None) == "an alert is in front"
    assert device_state._alert(ProbedState(), tree, None) == "none"


def test_a_state_says_itself_keeps_what_was_read_and_compares_only_that() -> None:
    state = DeviceState(
        {"orientation": "portrait (as last read)", "appearance": "dark", "text_size": "unknown (no reader)"}
    )
    assert state.short() == "orientation portrait (as last read) · appearance dark (sim_device state says more)"
    assert state.baseline() == {"appearance": "dark"}
    assert state.drift({"appearance": "light", "orientation": "landscape_left", "text_size": "large"}) == [
        "appearance: was light, now dark"
    ]
    assert state.drift({"appearance": "dark"}) == []
    assert state.text().splitlines()[0] == "orientation: portrait (as last read)"


def test_a_baseline_file_that_cannot_be_read_holds_none(tmp_path: Path) -> None:
    path = tmp_path / "baselines.json"
    path.write_text("[]")
    assert Baselines(path).get("u") is None
    path.write_text("not json")
    assert Baselines(path).get("u") is None
    path.write_text('{"u": {"appearance": "dark"}, "v": "odd"}')
    assert Baselines(path).get("u") == {"appearance": "dark"} and Baselines(path).get("v") is None
    kept = Baselines()
    kept.save("u", {"appearance": "dark"})
    assert kept.get("u") == {"appearance": "dark"}


async def test_reading_errors_leave_the_keys_unknown() -> None:
    class Failing:
        async def display(self, udid: str) -> DisplayState:
            raise DeviceControlError("no display")

        async def probe(self, udid: str, apps: Any) -> ProbedState:
            raise DeviceControlError("no probe")

    class Plain:
        async def display(self, udid: str) -> DisplayState:
            return DisplayState(appearance="dark")

    assert await device_state._display(Failing(), "u") == DisplayState()
    assert await device_state._probe(Failing(), "u", []) == ProbedState()
    assert await device_state._probe(Plain(), "u", []) == ProbedState()

    async def unreadable() -> Any:
        raise RuntimeError("gone")

    async def odd() -> Any:
        return ["not", "a", "document"]

    assert await device_state._document(unreadable) is None and await device_state._document(odd) is None

    class Blind:
        async def look(self, instance: Any) -> ScreenTree:
            raise ActionError("the screen cannot be read")

    assert await device_state._look(Blind(), SimpleNamespace()) == (None, "the screen cannot be read")  # type: ignore[arg-type]
    assert device_state._input_path(SimpleNamespace(session=None, connector="idb"), ProbedState()) == "idb connector"  # type: ignore[arg-type]


class Changes:
    def __init__(self, failing: bool = False) -> None:
        self.done: list[tuple[str, Any]] = []
        self.failing = failing

    async def contrast(self, on: bool) -> None:
        if self.failing:
            raise DeviceControlError("simctl refused")
        self.done.append(("contrast", on))

    async def reduce_motion(self, on: bool) -> None:
        self.done.append(("reduce_motion", on))


class Turning:
    def __init__(self, lies: str | None) -> None:
        self.lies = lies

    async def rotate(self, instance: Any, caller: Caller, orientation: str) -> Any:
        return SimpleNamespace(orientation=self.lies)


def instance(*capabilities: Capability) -> Any:
    return SimpleNamespace(capabilities=frozenset(capabilities), connector="simctl", overrides={}, name="P")


@pytest.mark.parametrize(
    ("lies", "left"),
    [
        ("portrait_upside_down", []),
        ("portrait", ["orientation: the device was turned, but the app on screen does not turn to upside_down"]),
        (None, []),
    ],
)
async def test_reset_turns_the_device_and_says_when_the_app_does_not_follow(lies: str | None, left: list[str]) -> None:
    manager = SimpleNamespace(changes=lambda instance: Changes())
    now = DeviceState({"orientation": "portrait"})
    done, not_done = await reset(
        manager,  # type: ignore[arg-type]
        Turning(lies),  # type: ignore[arg-type]
        instance(Capability.ROTATE),
        CALLER,
        {"orientation": "upside_down"},
        now,
    )
    assert not_done == left and done == ([] if left else ["orientation upside_down"])


async def test_reset_puts_switches_back_and_says_what_it_cannot() -> None:
    changes = Changes()
    manager = SimpleNamespace(changes=lambda instance: changes)
    now = DeviceState(
        {
            "contrast": "on",
            "reduce_motion": "on",
            "appearance": "dark",
            "location": "set by SimMirror: there",
            "status_bar": OWN_STATUS_BAR,
        }
    )
    baseline = {
        "contrast": "off",
        "reduce_motion": "off",
        "appearance": "light",
        "location": NO_LOCATION,
        "status_bar": OWN_STATUS_BAR,
    }
    done, left = await reset(manager, Turning(None), instance(Capability.ACCESSIBILITY), CALLER, baseline, now)  # type: ignore[arg-type]
    assert done == ["contrast off", "reduce_motion off"] and changes.done == [
        ("contrast", False),
        ("reduce_motion", False),
    ]
    assert left == [
        "appearance: the simctl connector showing this device cannot change it",
        "location: the simctl connector showing this device cannot change it",
    ]
    failing = SimpleNamespace(changes=lambda instance: Changes(failing=True))
    _, left = await reset(failing, Turning(None), instance(Capability.ACCESSIBILITY), CALLER, {"contrast": "off"}, now)  # type: ignore[arg-type]
    assert left == ["contrast: could not be put back: simctl refused"]
