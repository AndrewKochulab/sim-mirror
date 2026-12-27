# SPDX-License-Identifier: Apache-2.0
"""A walkthrough's driver with no device: screens as a test writes them down, and what leads from one to the next.

    notes, note = [FlowThing("button", "New note")], [FlowThing("field", "Title"), FlowThing("button", "Save")]
    app = FakeDriver({"notes": notes, "note": note}, leads={"press New note": "note", "press Save": "notes"})
    result = await FlowPlayer(app, sleep=app.sleep, clock=app.clock).run(read_walkthrough(text))

What is typed into a field stands in it afterwards. `did` lists what was done, in the words `leads` uses. Everything
that can go wrong can be asked for: a screen that comes late, a thing drawn anew under the finger, a screen that cannot
be read, a driver that dies.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace

from sim_mirror.flows import schema
from sim_mirror.flows.driver import FlowDeed, FlowJudged, FlowLook, FlowThing, FlowTrouble
from sim_mirror.flows.model import Carried, Walkthrough

#: Everything a walkthrough may ask for.
EVERYTHING = frozenset({*schema.ACTS, *schema.RULES, *schema.NEEDS, "picture", "log"} - {"use"})


def deed_said(deed: FlowDeed) -> str:
    """A deed as `FakeDriver.did` and its `leads` name it: ``press Save``, ``type Groceries into Title``."""
    words = "***" if deed.secret else deed.words
    named = [thing.name or thing.kind for thing in (deed.thing, deed.to) if thing is not None]
    if deed.verb == "type":
        return f"type {words}" + (f" into {named[0]}" if named else "")
    parts = [deed.verb, *(["beside"] if deed.beside else []), *(["holding", deed.holding] if deed.holding else [])]
    return " ".join(part for part in (*parts, " to ".join(named), words, *deed.keys) if part)


class FakeDriver:
    """A `sim_mirror.seams.FlowDriver` over screens written down in a test. Its own clock runs only while the player
    waits, so a test of a long wait takes no time."""

    def __init__(
        self,
        screens: Mapping[str, Sequence[FlowThing]],
        leads: Mapping[str, str] | None = None,
        *,
        first: str | None = None,
        can: Collection[str] = EVERYTHING,
        gives: Mapping[str, str] | None = None,
        host: Callable[[Mapping[str, Carried]], FlowJudged] | None = None,
    ) -> None:
        #: The screens as they are written, which each `open` begins with again.
        self.screens = {name: list(things) for name, things in screens.items()}
        self.leads = dict(leads or {})
        self.first = first if first is not None else next(iter(self.screens), "")
        self.can: Collection[str] = frozenset(can)
        self.gives = dict(gives or {})
        #: Judges a step of the host's own.
        self.host = host
        #: What the screen reads besides its things' names, by screen: for words that stand in several pieces.
        self.text: dict[str, str] = {}
        #: What a rule answers; one that is not here holds.
        self.rules: dict[str, FlowJudged] = {}
        #: How many seconds each change of screen takes to be seen.
        self.takes_s = 0.0
        #: What the next calls raise, by method, one for each call: ``{"look": [FlowTrouble(...)]}``.
        self.trouble: dict[str, list[BaseException]] = {}
        #: How many times the thing about to be touched is drawn anew first.
        self.redraws = 0
        #: How many times the screen says that it still moves.
        self.unsettled = 0
        #: Told of each call by its name, before it is answered.
        self.asked: Callable[[str], None] = lambda name: None
        self.did: list[str] = []
        self.opened = self.closed = 0
        self.now = 0.0
        self._screen = ""
        self._shown: dict[str, list[FlowThing]] = {}
        self._next: tuple[float, str] | None = None

    # -- time ----------------------------------------------------------------------------------------------------------

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds

    # -- the seam ------------------------------------------------------------------------------------------------------

    @property
    def screen(self) -> str:
        """The name of the screen shown now."""
        if self._next is not None and self.now >= self._next[0]:
            self._screen, self._next = self._next[1], None
        return self._screen

    async def open(self, walkthrough: Walkthrough, values: Mapping[str, str]) -> Mapping[str, str] | None:
        self.opened += 1
        self._screen, self._next = self.first, None
        self._shown = {name: list(things) for name, things in self.screens.items()}
        self._answer("open")
        return self.gives

    async def look(self, host: Mapping[str, Carried]) -> FlowLook:
        self._answer("look")
        return FlowLook(tuple(self._shown.get(self.screen, ())), self.text.get(self.screen, ""))

    async def do(self, deed: FlowDeed) -> None:
        self._answer("do")
        if deed.thing is not None and self.redraws:
            self.redraws -= 1
            raise FlowTrouble(f"{deed.thing.name} was drawn anew", "moved")
        said = deed_said(deed)
        self.did.append(said)
        if deed.verb == "type" and deed.thing is not None:
            things = self._shown[self.screen]
            things[things.index(deed.thing)] = replace(deed.thing, value=deed.words)
        self._lead(said)

    async def check(self, rule: str, host: Mapping[str, Carried]) -> FlowJudged:
        self._answer("check")
        if rule:
            return self.rules.get(rule, FlowJudged(True))
        return self.host(host) if self.host is not None else FlowJudged(True)

    async def settled(self) -> bool:
        self._answer("settled")
        if self.unsettled:
            self.unsettled -= 1
            return False
        return True

    async def relaunch(self) -> None:
        self._answer("relaunch")
        self.did.append("relaunch")
        self._lead("relaunch", self.first)

    async def picture(self) -> bytes | None:
        self._answer("picture")
        return b"\x89PNG " + self.screen.encode()

    async def log(self) -> Sequence[str]:
        self._answer("log")
        return [f"did {said}" for said in self.did]

    async def close(self) -> None:
        self.closed += 1
        self._answer("close")

    def _answer(self, name: str) -> None:
        self.asked(name)
        if self.trouble.get(name):
            raise self.trouble[name].pop(0)

    def _lead(self, said: str, otherwise: str = "") -> None:
        to = self.leads.get(said, otherwise)
        if to:
            self._next = (self.now + self.takes_s, to)
