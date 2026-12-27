# SPDX-License-Identifier: Apache-2.0
"""A person's input from a viewer: only the whitelist, in points, one stream per finger, text by the pasteboard, and on
a mirror only the appearance."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable
from typing import Any

import pytest

from sim_mirror.connectors.base import ConnectorError, HidEvent
from sim_mirror.core import gestures
from sim_mirror.core.control import SimulatorControl
from sim_mirror.core.device_changes import DeviceChanges
from sim_mirror.core.screen_input import Command, PersonInput, translate
from sim_mirror.platform.simctl import Simctl
from sim_mirror.protocol import SCROLL_MAX_PT, TEXT_MAX_CHARS
from sim_mirror.reasons import code_of
from sim_mirror.testing.fakes import BOOTED_UDID, SCREEN, FakeEngine, FakeKeyboard, FakeXcrun


@pytest.mark.parametrize(
    ("message", "command"),
    [
        ({"type": "touch", "phase": "down", "nx": 0.5, "ny": 0.25}, Command("touch", phase="down", x=201.0, y=218.5)),
        ({"type": "touch", "phase": "move", "nx": 0, "ny": 1}, Command("touch", phase="move", x=0.0, y=874.0)),
        ({"type": "touch", "phase": "cancel", "nx": 1, "ny": 0}, Command("touch", phase="cancel", x=402.0, y=0.0)),
        ({"type": "touch", "phase": "hover", "nx": 0.5, "ny": 0.5}, None),
        ({"type": "touch", "phase": "down", "nx": 1.5, "ny": 0.5}, None),
        ({"type": "touch", "phase": "down", "nx": True, "ny": 0.5}, None),
        ({"type": "touch", "phase": "down", "nx": "0.5", "ny": 0.5}, None),
        ({"type": "scroll", "nx": 0.5, "ny": 0.5, "dy": 120}, Command("scroll", x=201.0, y=437.0, dy=120.0)),
        (
            {"type": "scroll", "nx": 0.5, "ny": 0.5, "dy": -99999},
            Command("scroll", x=201.0, y=437.0, dy=-SCROLL_MAX_PT),
        ),
        ({"type": "scroll", "nx": 0.5, "ny": 0.5, "dy": False}, None),
        ({"type": "scroll", "nx": 0.5, "ny": 0.5}, None),
        ({"type": "scroll", "nx": -1, "ny": 0.5, "dy": 10}, None),
        ({"type": "button", "name": "home"}, Command("button", name="home")),
        ({"type": "button", "name": "apple_pay"}, None),
        ({"type": "key", "name": "return"}, Command("key", name="return")),
        ({"type": "key", "name": "f13"}, None),
        ({"type": "appearance", "mode": "dark"}, Command("appearance", name="dark")),
        ({"type": "appearance", "mode": "sepia"}, None),
        ({"type": "text", "text": "café 😀"}, Command("text", text="café 😀")),
        ({"type": "text", "text": ""}, None),
        ({"type": "text", "text": "x" * (TEXT_MAX_CHARS + 1)}, None),
        ({"type": "text", "text": "a\x00b"}, None),
        ({"type": "text", "text": 42}, None),
        ({"type": "install", "path": "/tmp/Evil.app"}, None),
        ({"type": "open_url", "url": "file:///etc/hosts"}, None),
        (["touch"], None),
        (
            {"type": "multi_touch", "phase": "down", "fingers": [{"nx": 0.25, "ny": 0.5}, {"nx": 0.75, "ny": 0.5}]},
            Command("multi_touch", phase="down", x=100.5, y=437.0, x2=301.5, y2=437.0),
        ),
        ({"type": "multi_touch", "phase": "up", "fingers": [{"nx": 0, "ny": 0}, {"nx": 1, "ny": 1}]},
         Command("multi_touch", phase="up", x=0.0, y=0.0, x2=402.0, y2=874.0)),
        ({"type": "multi_touch", "phase": "down", "fingers": [{"nx": 0.5, "ny": 0.5}]}, None),
        ({"type": "multi_touch", "phase": "down", "fingers": [{"nx": 0.5, "ny": 0.5}] * 3}, None),
        ({"type": "multi_touch", "phase": "down", "fingers": [{"nx": 0.5, "ny": 0.5}, {"nx": 2, "ny": 0.5}]}, None),
        ({"type": "multi_touch", "phase": "down", "fingers": [{"nx": 0.5, "ny": 0.5}, [0.5, 0.5]]}, None),
        ({"type": "multi_touch", "phase": "hover", "fingers": [{"nx": 0.5, "ny": 0.5}] * 2}, None),
        ({"type": "multi_touch", "phase": "down", "fingers": "two"}, None),
    ],
)  # fmt: skip
def test_translate_is_a_whitelist_and_speaks_in_points(message: Any, command: Command | None) -> None:
    assert translate(message, SCREEN) == command


def make(
    engine: FakeEngine | None = None,
    *,
    mirror: bool = False,
    typing: str = "auto",
    us: bool = False,
    multitouch: bool = False,
    runtime: str = "",
) -> tuple[PersonInput, FakeEngine, FakeXcrun, list[int]]:
    engine = engine or FakeEngine()
    xcrun = FakeXcrun()
    touched: list[int] = []
    person = PersonInput(
        None if mirror else engine,
        DeviceChanges().on(SimulatorControl(Simctl(xcrun)), BOOTED_UDID, remember=False),
        on_touch=lambda: touched.append(1),
        typing=typing,
        keyboard_is_us=FakeKeyboard(us=us),
        multitouch=multitouch,
        connector="idb",
        runtime=runtime,
    )
    return person, engine, xcrun, touched


async def test_a_finger_is_one_stream_from_down_through_its_moves_to_up() -> None:
    person, engine, _xcrun, touched = make()
    await person.run(Command("touch", phase="down", x=10, y=20))
    await person.run(Command("touch", phase="move", x=10, y=40))
    await person.run(Command("touch", phase="up", x=10, y=60))
    assert engine.hid_events == [
        HidEvent.touch("down", 10, 20),
        HidEvent.touch("down", 10, 40),
        HidEvent.touch("up", 10, 60),
    ]
    assert len(touched) == 3


async def test_a_stray_move_is_ignored_and_a_finger_left_down_is_lifted_where_it_was() -> None:
    person, engine, _xcrun, _touched = make()
    await person.run(Command("touch", phase="move", x=1, y=1))
    await person.run(Command("touch", phase="up", x=1, y=1))
    await person.run(Command("touch", phase="down", x=5, y=5))
    await person.run(Command("touch", phase="down", x=9, y=9))
    await person.run(Command("touch", phase="move", x=9, y=12))
    await person.close()
    await person.close()
    assert engine.hid_events == [
        HidEvent.touch("down", 5, 5),
        HidEvent.touch("up", 5, 5),
        HidEvent.touch("down", 9, 9),
        HidEvent.touch("down", 9, 12),
        HidEvent.touch("up", 9, 12),
    ]
    await person.run(Command("touch", phase="down", x=3, y=3))
    await person.run(Command("touch", phase="cancel", x=4, y=4))
    assert engine.hid_events[-1] == HidEvent.touch("up", 4, 4)


def pinch(phase: str, spread: float) -> Command:
    return Command("multi_touch", phase=phase, x=201 - spread / 2, y=437, x2=201 + spread / 2, y2=437)


async def test_two_fingers_are_one_stream_on_a_device_that_takes_them() -> None:
    person, engine, _xcrun, touched = make(multitouch=True)
    await person.run(pinch("down", 100))
    await person.run(pinch("move", 150))
    # A one-finger move belongs to no finger that is down: dropped, not played as part of the pinch.
    await person.run(Command("touch", phase="move", x=5, y=5))
    await person.run(pinch("up", 200))
    await person.run(pinch("down", 50))
    await person.run(pinch("cancel", 60))
    assert engine.hid_events == [
        HidEvent.fingers("down", (151, 437), (251, 437)),
        HidEvent.fingers("down", (126, 437), (276, 437)),
        HidEvent.fingers("up", (101, 437), (301, 437)),
        HidEvent.fingers("down", (176, 437), (226, 437)),
        HidEvent.fingers("up", (171, 437), (231, 437)),
    ]
    assert len(touched) == 6
    # A finger going down lifts the pinch still down, wherever it last was.
    await person.run(pinch("down", 40))
    await person.run(Command("touch", phase="down", x=9, y=9))
    await person.close()
    assert engine.hid_events[-4:] == [
        HidEvent.fingers("down", (181, 437), (221, 437)),
        HidEvent.fingers("up", (181, 437), (221, 437)),
        HidEvent.touch("down", 9, 9),
        HidEvent.touch("up", 9, 9),
    ]


async def test_two_fingers_are_refused_where_the_device_takes_one_and_never_played_as_one() -> None:
    person, engine, _xcrun, _touched = make()
    await person.run(Command("touch", phase="down", x=9, y=9))
    with pytest.raises(ConnectorError, match="idb touches the screen with one finger at a time, so it cannot pinch"):
        await person.run(pinch("down", 100))
    await person.run(pinch("move", 150))
    await person.run(pinch("up", 200))
    # The finger that was down lifted first; nothing of the pinch reached the device.
    assert engine.hid_events == [HidEvent.touch("down", 9, 9), HidEvent.touch("up", 9, 9)]


async def test_a_finger_the_device_refused_says_so_when_it_lifts_and_the_next_still_goes_down() -> None:
    class Broken(FakeEngine):
        async def hid(self, events: AsyncIterable[HidEvent]) -> None:
            async for _event in events:
                raise ConnectorError("sending input failed: companion gone")

    person, _engine, _xcrun, _touched = make(Broken())
    await person.run(Command("touch", phase="down", x=1, y=1))
    for _ in range(10):
        await asyncio.sleep(0)
    # It was dropped without a word, so a person touched a screen that did nothing and was not told.
    with pytest.raises(ConnectorError, match="companion gone"):
        await person.run(Command("touch", phase="up", x=1, y=1))
    await person.run(Command("touch", phase="down", x=2, y=2))
    for _ in range(10):
        await asyncio.sleep(0)
    with pytest.raises(ConnectorError, match="companion gone"):
        await person.run(Command("touch", phase="down", x=3, y=3))
    # A viewer that went away hears nothing, so a finger still down is let go quietly.
    await person.close()


async def test_scrolls_buttons_keys_and_text_become_gestures_and_appearance_a_setting() -> None:
    person, engine, xcrun, _touched = make()
    await person.run(Command("scroll", x=200, y=400, dy=100))
    assert engine.hid_events[0] == HidEvent.touch("down", 200, 400)
    assert engine.hid_events[-1] == HidEvent.touch("up", 200, 300)
    engine.hid_events.clear()
    await person.run(Command("button", name="home"))
    assert engine.hid_events == [event for _at, event in gestures.button("home")]
    engine.hid_events.clear()
    await person.run(Command("key", name="return"))
    assert [event.code for event in engine.hid_events] == [40, 40]
    engine.hid_events.clear()
    await person.run(Command("text", text="café"))
    assert xcrun.calls[-1].args == ("simctl", "pbcopy", BOOTED_UDID) and xcrun.calls[-1].input_data == "café".encode()
    assert [event.code for event in engine.hid_events] == [
        gestures.COMMAND_KEY,
        gestures.V_KEY,
        gestures.V_KEY,
        gestures.COMMAND_KEY,
    ]
    await person.run(Command("appearance", name="dark"))
    assert xcrun.calls[-1].args == ("simctl", "ui", BOOTED_UDID, "appearance", "dark")


async def test_a_button_the_device_does_not_have_is_refused_before_it_reaches_the_device() -> None:
    engine = FakeEngine()
    person = PersonInput(
        engine,
        DeviceChanges().on(SimulatorControl(Simctl(FakeXcrun())), BOOTED_UDID, remember=False),
        buttons=("home", "lock"),
    )
    with pytest.raises(ConnectorError, match="this device has no back button to press; it has home, lock"):
        await person.run(Command("button", name="back"))
    assert engine.hid_events == []


async def test_text_is_typed_as_keys_where_it_can_be_and_the_setting_allows_and_pasted_otherwise() -> None:
    person, engine, xcrun, _touched = make(us=True)
    await person.run(Command("text", text="Hi"))
    assert xcrun.calls == [] and engine.hid_events == [event for _at, event in gestures.typed("Hi") or []]
    for typing, us in (("auto", False), ("paste", True)):
        person, engine, xcrun, _touched = make(typing=typing, us=us)
        await person.run(Command("text", text="Hi"))
        assert xcrun.argv() == [("simctl", "pbcopy", BOOTED_UDID)] and len(engine.hid_events) == 4
    person, engine, xcrun, _touched = make(typing="keys", us=False)
    await person.run(Command("text", text="Hi"))
    assert xcrun.calls == [] and len(engine.hid_events) == 6


async def test_a_device_that_types_text_whole_is_sent_a_persons_text_as_it_is() -> None:
    engine = FakeEngine()
    xcrun = FakeXcrun()
    person = PersonInput(
        engine,
        DeviceChanges().on(SimulatorControl(Simctl(xcrun)), BOOTED_UDID, remember=False),
        typing="paste",
        text=engine,
    )
    await person.run(Command("text", text="naïve"))
    assert engine.typed == ["naïve"] and engine.hid_events == [] and xcrun.calls == []


async def test_text_that_has_to_be_pasted_is_refused_by_name_where_a_paste_would_never_appear() -> None:
    person, engine, xcrun, _touched = make(us=True, runtime="iOS 27.0")
    await person.run(Command("text", text="Hi"))
    assert len(engine.hid_events) == 6
    with pytest.raises(ConnectorError, match="has to be pasted, since 'é' has no key") as refused:
        await person.run(Command("text", text="é"))
    assert code_of(str(refused.value)) == "text_refused" and "iOS 27.0 refuses that" in str(refused.value)
    assert xcrun.calls == [] and len(engine.hid_events) == 6


async def test_a_mirror_takes_only_the_appearance() -> None:
    person, engine, xcrun, touched = make(mirror=True)
    for command in (Command("touch", phase="down", x=1, y=1), Command("key", name="return"), Command("text", text="x")):
        await person.run(command)
    assert engine.hid_events == [] and xcrun.calls == [] and touched == []
    await person.run(Command("appearance", name="light"))
    assert xcrun.argv() == [("simctl", "ui", BOOTED_UDID, "appearance", "light")] and touched == [1]
    await person.close()


@pytest.mark.parametrize(
    "message,command",
    [
        ({"type": "pointer", "action": "secondary", "nx": 0.5, "ny": 0.5}, Command("right_click", x=201, y=437)),
        ({"type": "pointer", "action": "hover", "nx": 0.5, "ny": 0.5}, Command("hover", x=201, y=437)),
        ({"type": "pointer", "action": "other", "nx": 0.5, "ny": 0.5}, None),
        ({"type": "wheel", "nx": 0.5, "ny": 0.5, "dx": 12, "dy": -20}, Command("scroll", x=201, y=437, dx=12, dy=-20)),
        ({"type": "wheel", "nx": 0.5, "ny": 0.5, "dx": float("nan"), "dy": 1}, None),
        ({"type": "wheel", "nx": 0.5, "ny": 0.5, "dx": True, "dy": 1}, None),
        ({"type": "chord", "chord": "cmd+s"}, Command("keys", text="cmd+s")),
        ({"type": "chord", "chord": ""}, None),
        ({"type": "chord", "chord": "\0"}, None),
    ],
)
def test_window_input_translation_is_additive_and_bounded(message, command):
    assert translate(message, SCREEN) == command


async def test_window_input_uses_only_the_app_sink_and_never_simulator_gestures():
    from sim_mirror.testing.macos import FakeMacApp

    app = FakeMacApp()
    person, _, xcrun, touched = make(app)
    for command in [
        Command("right_click", x=2, y=3),
        Command("hover", x=4, y=5),
        Command("keys", text="cmd+s"),
        Command("scroll", x=6, y=7, dx=8, dy=9),
    ]:
        await person.run(command)
    assert [action["kind"] for action in app.mac_actions] == ["right_click", "hover", "keys", "scroll"]
    assert app.mac_actions[-1] == {"kind": "scroll", "x": 6, "y": 7, "dx": 8, "dy": 9}
    assert app.mac_actions[2]["text"] == "cmd+s"
    assert app.hid_events == [] and not xcrun.calls and len(touched) == 4
    other, _, _, _ = make()
    with pytest.raises(ConnectorError, match="window pointer input"):
        await other.run(Command("hover", x=1, y=1))
