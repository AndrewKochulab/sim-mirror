# SPDX-License-Identifier: Apache-2.0
"""A step brings what must come of it: met at once, met late, never, on a screen that cannot be read -- and scrolling to
what is further down a list."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from tests.unit.core.test_actions_named import CALLER, node

from sim_mirror.connectors.base import ConnectorError
from sim_mirror.core import checks
from sim_mirror.core.actions import Acted, ActionError, AgentActions, check_steps
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.testing.fakes import FULL_CONTROL, FakeConnector, FakeEngine
from sim_mirror.testing.rig import DeviceRig

ROWS = 30
SEEN = 8


class Phone(FakeEngine):
    """An app that answers: Save says Saved after a while, Broken does nothing, and its list moves with a swipe."""

    def __init__(self) -> None:
        super().__init__()
        self.now = lambda: 0.0
        #: How long after a press on Save what it brings is on the screen.
        self.takes_s = 0.0
        self.saved_at: float | None = None
        self.top = 0
        self.moves = True
        #: How many reads fail from here on.
        self.blind = 0
        self.reads = 0

    async def hid(self, events: Any) -> None:
        begun = len(self.hid_events)
        await super().hid(events)
        touches = [event for event in self.hid_events[begun:] if event.kind == "touch"]
        first, last = touches[0], touches[-1]
        if abs(first.y - last.y) > 20:
            step = SEEN - 2 if first.y > last.y else 2 - SEEN
            self.top = min(max(self.top + step, 0), ROWS - SEEN) if self.moves else self.top
        elif first.y < 100 and first.x < 100:
            self.saved_at = self.now()

    async def accessibility(self) -> Any:
        self.reads += 1
        if self.blind:
            self.blind -= 1
            raise ConnectorError("the tree is being built")
        done = self.saved_at is not None and self.now() - self.saved_at >= self.takes_s
        listed = [node("Cell", f"Row {n}", 200 + 60 * at) for at, n in enumerate(range(self.top, self.top + SEEN))]
        # Two further down are on the tree already, below the edge of the screen, as a list keeps them.
        listed += [
            node("Cell", f"Row {n}", 900 + n * 60) for n in range(self.top + SEEN, min(self.top + SEEN + 2, ROWS))
        ]
        return {
            "elements": [
                node(
                    "Application", "Notes", 0,
                    *([] if done else [node("Button", "Save", 60, w=80)]),
                    *([node("StaticText", "Saved", 60, w=80)] if done else []),
                    node("Button", "Broken", 60, x=200, w=80),
                    node("Button", "Send", 110, w=80, enabled=False),
                    node("TextField", "Title", 150, value="Milk"),
                    node("Switch", "Wi-Fi", 700, value="1"),
                    *listed,
                    h=874, w=402,
                )
            ]
        }  # fmt: skip


class Bench:
    def __init__(self, rig: DeviceRig, instance: DeviceInstance, phone: Phone) -> None:
        self.rig, self.instance, self.phone = rig, instance, phone
        self.actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=self.sleep)
        phone.now = rig.clock

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.advance(seconds)
        await asyncio.sleep(0)

    async def act(self, *steps: Any) -> Acted:
        return await self.actions.perform(self.instance, CALLER, list(steps), snapshot="none")

    async def looks(self, *asked: Any) -> Acted:
        return await self.act({"expect": list(asked)})


@pytest.fixture
async def here(tmp_path: Path) -> Bench:
    phone = Phone()
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=phone, capabilities=FULL_CONTROL))
    return Bench(rig, await rig.up(), phone)


SAVE = {"tap": {"button": "Save"}}
SAVED = [{"see": "Saved", "within": "2s"}, {"gone": {"button": "Save"}}]


async def test_a_step_whose_result_is_there_at_once_passes_and_says_so(here: Bench) -> None:
    acted = await here.act({**SAVE, "expect": SAVED})
    assert not acted.failed and acted.completed_steps == 1, acted.text
    assert acted.text.startswith('ok tap e1 "Save" (40,80) +')
    assert acted.text.endswith("· “Saved”, button “Save” gone: so after 0ms")


async def test_a_result_that_comes_late_is_waited_for_with_no_pause_in_between(here: Bench) -> None:
    here.phone.takes_s = 1.4
    acted = await here.act({**SAVE, "expect": SAVED}, {"tap": {"button": "Broken"}})
    assert not acted.failed and acted.completed_steps == 2
    waited = int(acted.text.splitlines()[0].rsplit("after ", 1)[1].removesuffix("ms"))
    assert 1400 <= waited < 2000


async def test_a_tap_that_did_nothing_fails_by_its_check_and_says_what_was_there(here: Bench) -> None:
    acted = await here.act({"tap": {"button": "Broken"}, "expect": SAVED}, {"tap": {"button": "Save"}})
    assert acted.failed and (acted.completed_steps, acted.failed_step) == (0, 1), "what follows is not tried"
    [step] = acted.played
    assert step.code == "not_met"
    assert step.said.startswith(
        'the step was played (tap e2 "Broken" (240,80)), and did not see “Saved” within 2 s; saw'
    )
    assert "button “Save”" in step.said and "text “Saved”" not in step.said
    assert here.phone.saved_at is None


async def test_a_screen_that_cannot_be_read_is_read_again_and_one_that_never_reads_passes_nothing(here: Bench) -> None:
    await here.actions.read(here.instance, CALLER, 120)
    here.phone.blind = 2
    met = await here.looks({"see": {"button": "Save"}})
    assert not met.failed, met.text
    here.phone.blind = 10_000
    never = await here.looks({"gone": {"button": "Save"}, "within": "500ms"})
    assert never.failed and never.played[0].code == "unreadable"
    assert "nobody can tell whether there is button “Save” gone: the screen could not be read" in never.played[0].said


@pytest.mark.parametrize(
    ("asked", "wrong"),
    [
        ({"see": "Milk"}, None),
        ({"see": {"button": "Save"}}, None),
        ({"see": "Milky"}, "did not see “Milky”"),
        ({"gone": {"dialog": True}}, None),
        ({"gone": {"button": "Save"}}, "still saw button “Save”"),
        ({"on": {"switch": "Wi-Fi"}}, None),
        ({"off": {"switch": "Wi-Fi"}}, "switch “Wi-Fi” is on"),
        ({"on": {"switch": "Bluetooth"}}, "there is no switch “Bluetooth”"),
        ({"on": {"button": "Save"}}, "button “Save” does not say whether it is on"),
        ({"disabled": {"button": "Send"}}, None),
        ({"disabled": {"button": "Save"}}, "button “Save” is free"),
        ({"count": 0, "of": {"alert": True}}, None),
        ({"count": SEEN, "of": {"row": True}}, None),
        ({"count": 3, "of": {"row": True}}, "saw 8 of row, not 3"),
        ({"value": "Milk", "of": {"field": "Title"}}, None),
        ({"value": "Bread", "of": {"field": "Title"}}, "field “Title” is “Milk”, not “Bread”"),
    ],
)
async def test_each_check_holds_or_says_what_it_saw(here: Bench, asked: dict[str, Any], wrong: str | None) -> None:
    acted = await here.looks({**asked, "within": "300ms"})
    if wrong is None:
        assert not acted.failed, acted.text
        return
    assert acted.failed and wrong in acted.played[0].said, acted.text
    assert acted.played[0].code == ("unreadable" if "does not say" in wrong else "not_met")
    assert not acted.played[0].said.startswith("the step was played"), "a step that only looks pressed nothing"


async def test_the_check_whose_time_is_up_first_is_the_one_said(here: Bench) -> None:
    acted = await here.looks({"see": "Bread", "within": "9s"}, {"see": "Eggs", "within": "300ms"})
    assert "did not see “Eggs” within 0.3 s" in acted.played[0].said


async def test_a_check_ends_with_its_call(here: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sim_mirror.core.actions.CALL_S", 1.0)
    acted = await here.looks({"see": "Bread", "within": "60s"})
    assert acted.failed and "did not see “Bread” within 1" in acted.played[0].said


@pytest.mark.parametrize(
    ("asked", "why"),
    [
        ([], "expect takes 1 to 10 checks"),
        ([{"see": "a"}] * 11, "expect takes 1 to 10 checks"),
        ("Saved", "a check is"),
        ({"see": "Saved", "gone": "Save"}, "a check is"),
        ({"see": "Saved", "for": 3}, 'see does not take "for"'),
        ({"see": "Saved", "of": "x"}, 'see does not take "of"'),
        ({"gone": "e4"}, 'gone takes a name, not a ref like "e4"'),
        ({"see": " "}, "see says what it is asked of"),
        ({"see": {"buton": "Save"}}, "is not a kind"),
        ({"count": True, "of": "x"}, "count is how many there must be"),
        ({"count": 2}, "count says what it is asked of"),
        ({"value": 3, "of": "x"}, "value is the text it must hold"),
        ({"see": "Saved", "within": "soon"}, "within is how long"),
        ({"see": "Saved", "within": 5}, "within is how long"),
        ({"see": "Saved", "within": "9m"}, "within is how long"),
        ({"see": "Saved", "within": True}, "within is how long"),
    ],
)
async def test_a_check_asked_for_wrongly_is_refused_before_anything_plays(here: Bench, asked: Any, why: str) -> None:
    with pytest.raises(ActionError, match=why) as refused:
        await here.act({**SAVE, "expect": asked})
    assert refused.value.code == "bad_arguments" and "step 1: " in str(refused.value)
    assert here.phone.saved_at is None


def test_within_is_written_as_in_a_walkthrough() -> None:
    from sim_mirror.core.actions import by_name

    asked = [{"see": "a", "within": value} for value in ("3s", "500ms", 700, "2m")] + [{"see": "a"}]
    assert [one.within_s for one in checks.expected(asked, by_name)] == [3.0, 0.5, 0.7, 120.0, 5.0]


# -- scroll_to -------------------------------------------------------------------------------------------------------


async def test_what_is_further_down_a_list_is_scrolled_to_and_can_then_be_pressed(here: Bench) -> None:
    acted = await here.act({"scroll_to": {"row": "Row 20"}}, {"tap": {"row": "Row 20"}})
    assert not acted.failed, acted.text
    assert acted.played[0].said.startswith("scroll to cell “Row 20”") and "found after 3 swipes" in acted.played[0].said
    assert here.phone.top <= 20 < here.phone.top + SEEN, "it is on the screen, not only in the tree"
    again = await here.act({"scroll_to": {"row": "Row 20"}})
    assert "is on the screen" in again.text
    back = await here.act({"scroll_to": {"row": "Row 0"}, "way": "up", "expect": {"see": "Row 1"}})
    assert not back.failed and here.phone.top == 0, back.text


async def test_a_list_scrolled_to_its_end_and_back_says_what_is_there(here: Bench) -> None:
    acted = await here.act({"scroll_to": {"row": "Row 99"}})
    assert acted.failed and acted.played[0].code == "not_found"
    assert acted.played[0].said.startswith("there is no row “Row 99”, scrolled to both ends; saw")
    assert here.phone.top == 0, "down to the end, then up to the other"
    here.phone.moves = False
    begun = len(here.phone.hid_events)
    still = await here.act({"scroll_to": {"row": "Row 99", "in": {"text": "Nowhere"}}})
    ups = [event for event in here.phone.hid_events[begun:] if event.phase == "up"]
    assert still.failed and len(ups) == 2, "a screen that does not move is swiped once each way"


async def test_scrolling_begins_in_the_place_named_and_two_alike_are_refused(here: Bench) -> None:
    begun = len(here.phone.hid_events)
    await here.act({"scroll_to": {"row": "Row 12", "in": {"field": "Title"}}})
    first = here.phone.hid_events[begun]
    assert (round(first.x), round(first.y)) == (200, 170)
    acted = await here.act({"scroll_to": {"button": True}})
    assert acted.failed and acted.played[0].code == "several"


async def test_scrolling_stops_when_its_call_has_run_its_time(here: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sim_mirror.core.actions.CALL_S", 0.5)
    acted = await here.act({"scroll_to": {"row": "Row 29"}})
    assert acted.failed and here.phone.top < ROWS - SEEN


@pytest.mark.parametrize(
    ("step", "why"),
    [
        ({"scroll_to": "Row 3"}, "scroll_to names what to look for by its kind and name"),
        ({"scroll_to": {"row": "Row 3"}, "way": "north"}, "way is one of down, up, right, left"),
        ({"scroll_to": {"row": "Row 3"}, "ms": 3}, 'scroll_to does not take "ms"'),
        ({"scroll_to": {"rows": "Row 3"}}, "is not a kind"),
    ],
)
def test_what_cannot_be_scrolled_to_is_refused(step: dict[str, Any], why: str) -> None:
    with pytest.raises(ActionError, match=why):
        check_steps([step])
