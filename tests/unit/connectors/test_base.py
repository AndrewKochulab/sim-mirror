# SPDX-License-Identifier: Apache-2.0
"""What every connector shares: the protocol's capabilities, input events, reports and sessions."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable, AsyncIterator

import pytest

from sim_mirror.connectors import base
from sim_mirror.connectors.base import (
    INPUT_CAPABILITIES,
    IOS_BUTTONS,
    Capability,
    ConnectorReport,
    ConnectorUnavailable,
    DeviceSession,
    HidEvent,
    button_refusal,
    let_up,
)
from sim_mirror.protocol import CAPABILITIES
from sim_mirror.testing.fakes import FakeEngine


def test_the_capabilities_are_the_protocols_own_in_its_order() -> None:
    assert tuple(capability.value for capability in Capability) == CAPABILITIES
    assert Capability("input_touch") is Capability.INPUT_TOUCH and Capability.INPUT_TOUCH == "input_touch"
    assert all(capability.value.startswith("input_") for capability in INPUT_CAPABILITIES)


def test_input_events_are_made_by_what_they_are() -> None:
    assert HidEvent.touch("down", 1.5, 2.5) == HidEvent("touch", "down", x=1.5, y=2.5)
    assert HidEvent.press("home", "up").button == "home"
    assert HidEvent.key(40, "down").code == 40
    with pytest.raises(ValueError, match="not a button"):
        HidEvent.press("volume", "down")
    assert HidEvent.press("back", "down").button == "back"


def test_a_button_is_refused_saying_which_the_device_has() -> None:
    assert button_refusal("home", IOS_BUTTONS) is None
    assert (
        button_refusal("back", IOS_BUTTONS) == "this device has no back button to press; it has home, lock, side, siri"
    )
    assert button_refusal("home", ()) == "the home button cannot be pressed on this device: it takes no button presses"


def test_a_session_presses_a_simulators_buttons_unless_it_names_its_own_and_none_without_input_button() -> None:
    buttons = frozenset({Capability.INPUT_BUTTON})
    assert DeviceSession("fake", buttons, FakeEngine()).pressable == IOS_BUTTONS
    assert DeviceSession("fake", buttons, FakeEngine(), buttons=("back", "home")).pressable == ("back", "home")
    assert DeviceSession("fake", frozenset({Capability.INPUT_TOUCH}), FakeEngine(), buttons=("home",)).pressable == ()


def test_a_report_says_what_was_found_as_plain_data() -> None:
    report = ConnectorReport(
        "idb", True, frozenset({Capability.SCREENSHOT, Capability.INPUT_KEY}), {"idb_companion": "/x"}
    )
    assert report.to_dict() == {
        "name": "idb",
        "available": True,
        "capabilities": ["input_key", "screenshot"],
        "versions": {"idb_companion": "/x"},
        "reasons": [],
        "kinds": ["simulator"],
    }
    assert ConnectorReport("simctl", False, reasons=("no xcrun",)).to_dict()["reasons"] == ["no xcrun"]
    assert ConnectorUnavailable("gone").status == 502 and ConnectorUnavailable("busy", 409).status == 409


async def test_a_session_is_alive_until_closed_or_its_helper_stops_and_closes_once() -> None:
    closes: list[int] = []
    helper = {"running": True}

    async def close() -> None:
        closes.append(1)

    session = DeviceSession(
        connector="fake",
        capabilities=frozenset({Capability.SCREENSHOT}),
        screen=FakeEngine(),
        is_alive=lambda: helper["running"],
        on_close=close,
    )
    assert session.alive and session.can(Capability.SCREENSHOT) and not session.can(Capability.INPUT_TOUCH)
    helper["running"] = False
    assert not session.alive
    helper["running"] = True
    await session.close()
    await session.close()
    assert closes == [1] and not session.alive
    plain = DeviceSession(connector="fake", capabilities=frozenset(), screen=FakeEngine())
    assert plain.alive and plain.fps_limit is None
    await plain.close()
    assert not plain.alive


def _stops(*events: HidEvent, error: BaseException | None = None) -> AsyncIterator[HidEvent]:
    async def some() -> AsyncIterator[HidEvent]:
        for event in events:
            yield event
        if error is not None:
            raise error

    return some()


async def test_what_is_down_goes_up_when_its_events_stop_early_and_only_then() -> None:
    sent: list[HidEvent] = []

    async def send(events: AsyncIterable[HidEvent]) -> None:
        async for event in events:
            sent.append(event)

    held, finger, moved = HidEvent.key(227, "down"), HidEvent.touch("down", 1, 2), HidEvent.touch("down", 3, 4)
    pressed, let = HidEvent.press("home", "down"), HidEvent.press("home", "up")
    with pytest.raises(ValueError, match="broken"):
        await let_up(_stops(pressed, let, held, finger, moved, error=ValueError("broken")), send)
    assert sent == [pressed, let, held, finger, moved, HidEvent.touch("up", 3, 4), HidEvent.key(227, "up")]
    sent.clear()
    await let_up(_stops(held, finger), send)
    assert sent == [held, finger], "whoever sends an event at a time lets go themselves"
    sent.clear()
    with pytest.raises(ValueError, match="none down"):
        await let_up(_stops(finger, HidEvent.touch("up", 1, 2), error=ValueError("none down")), send)
    assert len(sent) == 2


async def test_a_device_that_no_longer_answers_holds_nobody_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(base, "LET_UP_S", 0.01)
    tries: list[int] = []

    async def gone(events: AsyncIterable[HidEvent]) -> None:
        tries.append(1)
        async for _ in events:
            if len(tries) == 1:
                raise ConnectorUnavailable("the first word")
            await asyncio.Event().wait()

    with pytest.raises(ConnectorUnavailable, match="the first word"):
        await asyncio.wait_for(let_up(_stops(HidEvent.touch("down", 1, 2)), gone), 5)
    assert len(tries) == 2
