# SPDX-License-Identifier: Apache-2.0
"""Playing a walkthrough on a driver: a stream of events, and one result.

The player judges; the driver only looks and does (`sim_mirror.seams.FlowDriver`). Its rules:

* **By whole name and kind** (`core.find`). Two that match fail the step.
* **No step waits for a time.** It waits for something to be seen, as long as its patience lasts.
* **What was drawn anew between looking and pressing is looked for again.** A press that arrived is never made twice.
* **Four results.** ``passed``; ``failed``; ``flaky``, when it failed and passed as it was tried again; and
  ``not_judged``, when nobody can tell: the screen could not be read, the driver went away or cannot do what a step
  asks, somebody stopped it. What is not judged never counts as passed.
* **A secret is typed and never said**: not in an event, not in a result.

Nothing here knows a device, and it runs wherever Python does.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal, TypeVar

from sim_mirror.core import find
from sim_mirror.flows.driver import Box, FlowDeed, FlowJudged, FlowLook, FlowThing, FlowTrouble
from sim_mirror.flows.model import Act, Carried, Check, Row, Secret, Step, Target, Walkthrough, Words
from sim_mirror.flows.read import PLACEHOLDER

if TYPE_CHECKING:
    from sim_mirror.seams import FlowDriver

logger = logging.getLogger(__name__)
T = TypeVar("T")

#: ``{title}``, or ``{{title}}`` for the words themselves.
_BRACKETS = re.compile(rf"{PLACEHOLDER.pattern}|\{{\{{[A-Za-z][A-Za-z0-9_-]*\}}\}}")
#: How long a thing to press, or something to be seen, may take when its step does not say.
PATIENCE_MS = 8000
#: How long a step that is played only if something is there waits for it.
MAYBE_MS = 1500
#: How soon the screen is looked at again.
LOOK_AGAIN_S = 0.1
#: How long one call of a driver may take. One that never answers counts as gone.
DRIVER_S = 180.0
#: How many screenfuls ``scroll_to`` goes each way at most.
SCROLLS_MAX = 40
#: How many things a failed look names.
SAW_MAX = 12

Outcome = Literal["passed", "failed", "flaky", "not_judged"]
#: Why a step, or all of it, did not pass, as a word for a program:
#: ``not_there``, ``several``, ``covered``, ``not_seen``, ``still_there``, ``rule``, ``failed`` are failures;
#: ``unreadable``, ``cannot``, ``no_device``, ``person``, ``gone``, ``stopped``, ``too_little`` are not judged.
Cause = Literal[
    "", "not_there", "several", "covered", "not_seen", "still_there", "rule", "failed",
    "unreadable", "cannot", "no_device", "person", "gone", "stopped", "too_little",
]  # fmt: skip
_FAILURES = frozenset({"not_there", "several", "covered", "not_seen", "still_there", "rule", "failed"})
#: What is done only to a thing that is not held back.
_NEEDS_FREE = frozenset({"press", "type", "drag"})
_WHY_MISSING: Mapping[find.Missing, Cause] = {
    "held": "not_there",
    "none": "not_there",
    "several": "several",
    "covered": "covered",
    "no_place": "not_there",
}
StepState = Literal["passed", "failed", "skipped", "not_judged"]


@dataclass(frozen=True)
class FlowStep:
    """What became of one step."""

    #: Its place, from 1: ``3``, or ``3.2`` for the second step of the part the third one uses.
    number: str
    #: The line it begins on, in the file or in the part's own.
    line: int
    #: What it does, in words.
    said: str
    state: StepState
    why: str = ""
    cause: Cause = ""
    #: When it began, in milliseconds from the start of this try, and how long it took.
    at_ms: int = 0
    took_ms: int = 0
    #: Where what it was done to stood.
    box: Box | None = None


@dataclass(frozen=True)
class FlowTry:
    """One time it was played from the start."""

    state: StepState
    steps: tuple[FlowStep, ...] = ()
    why: str = ""
    cause: Cause = ""
    took_ms: int = 0
    #: What the screen showed when it did not pass, as its driver took it.
    picture: bytes | None = field(default=None, repr=False)
    #: The target's log of this try, where the driver keeps one.
    log: tuple[str, ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class FlowResult:
    """What came of a walkthrough."""

    outcome: Outcome
    #: Every time it was played; the last one decides.
    tries: tuple[FlowTry, ...]
    #: Why it did not pass, in a sentence; for ``flaky`` why it failed first.
    why: str = ""
    cause: Cause = ""
    #: The set of data it was played with, by its name.
    row: str = ""

    @property
    def steps(self) -> tuple[FlowStep, ...]:
        """The steps of the last try."""
        return self.tries[-1].steps if self.tries else ()

    @property
    def exit_code(self) -> int:
        """What a command ends with: 0 passed (flaky too), 1 failed, 3 no device to play on, 4 not judged. 2 is for a
        file with a fault, which is never played."""
        if self.outcome in ("passed", "flaky"):
            return 0
        return 1 if self.outcome == "failed" else 3 if self.cause == "no_device" else 4


EventKind = Literal["began", "step", "did", "ended_step", "paused", "went_on", "again", "ended"]


@dataclass(frozen=True)
class FlowEvent:
    """Something that happened while it is played, in order.

    ``began`` -- a try begins; ``step`` -- a step begins, with `step` as far as it is known; ``did`` -- its act was done
    to what stands at `step.box`; ``ended_step`` -- with what became of it; ``paused`` and ``went_on``; ``again`` -- it
    failed and is tried again; ``ended`` -- with `result`, once, last."""

    kind: EventKind
    #: Which time it is played, from 1.
    attempt: int = 1
    step: FlowStep | None = None
    result: FlowResult | None = None


class _Ended(Exception):
    """This try is over at the step being played."""

    def __init__(self, why: str, cause: Cause, *, placed: bool = False) -> None:
        super().__init__(why)
        self.why, self.cause = why, cause
        #: Whether `why` says already at which step.
        self.placed = placed


class _NotThere(Exception):
    """What a step is played only for is not there."""


def _number() -> str:
    return str(time.time_ns() // 1_000_000)[-7:]


class FlowPlayer:
    """Plays walkthroughs on one driver, one at a time.

    `places` are the names this target goes by -- ``iphone``, ``app`` -- for steps and files played only on some.
    `values` fill ``{name}`` beside the file's own data. `secrets` answers a secret's value by its name, or None."""

    def __init__(
        self,
        driver: FlowDriver,
        *,
        places: Collection[str] = (),
        values: Mapping[str, str] | None = None,
        secrets: Callable[[str], str | None] | None = None,
        patience_ms: int = PATIENCE_MS,
        number: Callable[[], str] = _number,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.driver = driver
        self.places = frozenset(places)
        self.values = dict(values or {})
        self.patience_ms = patience_ms
        self._secrets = secrets or (lambda name: None)
        self._number = number
        self._clock = clock
        self._sleep = sleep
        self._playing = False
        self._stopped = False
        self._go = asyncio.Event()
        self._go.set()

    # -- what a person does meanwhile --------------------------------------------------------------------------------

    def pause(self) -> None:
        """Hold still before the next thing is done. What is being done is finished first."""
        self._go.clear()

    def go_on(self) -> None:
        self._go.set()

    def stop(self) -> None:
        """End it before the next thing is done. Its result is ``not_judged``."""
        self._stopped = True
        self._go.set()

    # -- playing -----------------------------------------------------------------------------------------------------

    async def play(self, walkthrough: Walkthrough, *, row: Row | None = None) -> AsyncIterator[FlowEvent]:
        """Play it, and answer each thing that happens as it does. The last event has the result. Whoever stops
        listening stops it: close the stream (`contextlib.aclosing`), and the driver is closed too."""
        events: asyncio.Queue[FlowEvent] = asyncio.Queue()
        playing = asyncio.create_task(self.run(walkthrough, row=row, told=events.put_nowait))
        playing.add_done_callback(lambda _: events.put_nowait(FlowEvent("ended")))
        try:
            while True:
                event = await events.get()
                if event.kind == "ended" and event.result is None:
                    # It ended without a result: whatever went wrong is raised here.
                    await playing
                    return
                yield event
        finally:
            playing.cancel()
            with suppress(asyncio.CancelledError):
                await playing

    async def run(
        self,
        walkthrough: Walkthrough,
        *,
        row: Row | None = None,
        told: Callable[[FlowEvent], None] = lambda event: None,
    ) -> FlowResult:
        """Play it and answer its result. A file with rows is played once for each: pass the `row`."""
        if walkthrough.rows and row is None:
            raise ValueError("this walkthrough has rows of data: play it once with each, as row=…")
        if self._playing:
            raise RuntimeError("this player is playing already: one driver plays one walkthrough at a time")
        self._playing, self._stopped = True, False
        try:
            result = await self._tried(walkthrough, row, told)
        finally:
            self._playing = False
            self._go.set()
        told(FlowEvent("ended", max(1, len(result.tries)), result=result))
        return result

    async def _tried(self, walkthrough: Walkthrough, row: Row | None, told: Callable[[FlowEvent], None]) -> FlowResult:
        name = row.name if row is not None else ""
        tries: list[FlowTry] = []
        for attempt in range(1, walkthrough.retry + 2):
            one = await _Play(self, walkthrough, row, attempt, told).play()
            tries.append(one)
            if one.state != "failed" or attempt > walkthrough.retry:
                break
            told(FlowEvent("again", attempt))
        last, first = tries[-1], tries[0]
        if last.state == "passed" and len(tries) > 1:
            return FlowResult("flaky", tuple(tries), first.why, first.cause, name)
        # Once it failed it failed, also when the last try could not be judged.
        said = next((one for one in reversed(tries) if one.state == "failed"), last)
        outcome: Outcome = "passed" if said.state == "passed" else "failed" if said.state == "failed" else "not_judged"
        return FlowResult(outcome, tuple(tries), said.why, said.cause, name)


class _Play:
    """One try: from opening the driver to closing it."""

    def __init__(
        self,
        player: FlowPlayer,
        walkthrough: Walkthrough,
        row: Row | None,
        attempt: int,
        told: Callable[[FlowEvent], None],
    ) -> None:
        self.player = player
        self.driver = player.driver
        self.walkthrough = walkthrough
        self.attempt = attempt
        self.told = told
        self.values: dict[str, Words] = {"n": player._number(), **player.values, **walkthrough.data}
        self.values.update(row.data if row is not None else {})
        #: Every secret typed so far, by its name: taken out of whatever is said.
        self.hidden: dict[str, str] = {}
        self.steps: list[FlowStep] = []
        self.began = player._clock()
        #: How long it was held still: no patience runs out meanwhile.
        self.held_s = 0.0

    async def play(self) -> FlowTry:
        self.told(FlowEvent("began", self.attempt))
        why = ""
        cause: Cause = ""
        picture: bytes | None = None
        log: tuple[str, ...] = ()
        opened = False
        try:
            try:
                self._can_be_played()
                await self._still()
                opened = True
                await self._opened()
                await self._each(self.walkthrough.steps, "", self.values)
                if not any(step.state == "passed" for step in self.steps):
                    raise _Ended("not one of its steps was played here", "too_little")
            except _Ended as ended:
                why, cause = self._hidden(ended.why), ended.cause
                if opened and "picture" in self.driver.can and cause != "gone":
                    picture = await self._spare(self.driver.picture())
            if opened and "log" in self.driver.can and cause != "gone":
                log = tuple(self._hidden(line) for line in await self._spare(self.driver.log()) or ())
        finally:
            # Also when whoever waits for it gave up: what the driver holds is let go.
            if opened:
                await self._spare(self.driver.close())
        state: StepState = "passed" if not cause else "failed" if cause in _FAILURES else "not_judged"
        return FlowTry(state, tuple(self.steps), why, cause, self._ms(self.began), picture, log)

    # -- before the first step ---------------------------------------------------------------------------------------

    def _can_be_played(self) -> None:
        """End it at once when it is for elsewhere, or asks for what this driver never can. A step that may be passed
        over is not asked about until its turn comes."""
        walkthrough, can = self.walkthrough, self.driver.can
        if walkthrough.on and self.player.places and not self.player.places & set(walkthrough.on):
            raise _Ended(f"it is played on {', '.join(walkthrough.on)}, not here", "cannot")
        wanted = [key for key, value in vars(walkthrough.needs).items() if value]
        missing = [word for word in (*wanted, *walkthrough.always) if word not in can]
        missing += [
            word
            for step in walkthrough.steps
            if self._here(step) and step.when is None and not step.maybe
            for word in _asked(step)
            if word not in can
        ]
        if missing:
            raise _Ended(f"this cannot be done here: {', '.join(dict.fromkeys(missing))}", "cannot")

    async def _opened(self) -> None:
        given = await self._asked_of(
            self.driver.open(self.walkthrough, {k: v for k, v in self.values.items() if isinstance(v, str)})
        )
        self.values.update(given or {})

    def _here(self, step: Step) -> bool:
        return not step.only or not self.player.places or bool(self.player.places & set(step.only))

    # -- its steps ---------------------------------------------------------------------------------------------------

    async def _each(self, steps: Sequence[Step], before: str, values: Mapping[str, Words]) -> None:
        for place, step in enumerate(steps, 1):
            await self._step(step, f"{before}{place}", values)

    async def _step(self, step: Step, number: str, values: Mapping[str, Words]) -> None:
        began = self.player._clock()
        line = FlowStep(number, step.line, said(step), "passed", at_ms=self._ms(self.began))
        if not self._here(step):
            self._over(replace(line, state="skipped", why=f"only on {', '.join(step.only)}"))
            return
        try:
            filled = self._filled(step, values)
            line = replace(line, said=self._hidden(said(filled)))
            self.told(FlowEvent("step", self.attempt, line))
            await self._still()
            line = replace(line, box=await self._played(filled, number, values, line))
        except _NotThere as absent:
            line = replace(line, state="skipped", why=self._hidden(str(absent)))
        except _Ended as ended:
            state: StepState = "failed" if ended.cause in _FAILURES else "not_judged"
            line = replace(line, state=state, why=self._hidden(ended.why), cause=ended.cause)
            self._over(replace(line, took_ms=self._ms(began)))
            # A step of a part has said where it is; the one that uses the part adds nothing.
            where = "" if ended.placed else f"step {number}, line {step.line}: "
            raise _Ended(where + ended.why, ended.cause, placed=True) from None
        self._over(replace(line, took_ms=self._ms(began)))

    def _over(self, step: FlowStep) -> None:
        self.steps.append(step)
        self.told(FlowEvent("ended_step", self.attempt, step))

    async def _played(self, step: Step, number: str, values: Mapping[str, Words], line: FlowStep) -> Box | None:
        if step.when is not None:
            await self._waits_for(step.when, step)
        missing = [word for word in _asked(step) if word not in self.driver.can]
        if missing:
            raise _Ended(f"this cannot be done here: {', '.join(missing)}", "cannot")
        act, box = step.act, None
        if act is not None and act.verb == "use":
            await self._used(step, number, values)
        elif act is not None:
            box = await self._done(act, step)
            self.told(FlowEvent("did", self.attempt, replace(line, box=box)))
        if step.see or step.gone:
            await self._seen(step)
        elif act is None:
            await self._true("", step.host, self._patience(step))
        for rule in self.walkthrough.always:
            await self._true(rule, step.host, 0)
        return box

    async def _used(self, step: Step, number: str, values: Mapping[str, Words]) -> None:
        """Play the part a step uses, with what it is given."""
        assert step.act is not None
        name = str(step.act.words)
        part = self.walkthrough.parts.get(name)
        if part is None or (part.file and not part.steps):
            raise _Ended(f"the part “{name}” was not read with this file", "cannot")
        usual = {key: value for key, value in part.data.items() if value is not None}
        await self._each(part.steps, f"{number}.", {**values, **usual, **step.data})

    # -- doing -------------------------------------------------------------------------------------------------------

    def _patience(self, step: Step) -> int:
        return step.within_ms if step.within_ms is not None else self.player.patience_ms

    async def _done(self, act: Act, step: Step) -> Box | None:
        """Do what a step does, once, to what it names: answered by where that stood."""
        words, secret = self._words(act.words)
        if act.verb == "relaunch":
            await self._asked_of(self.driver.relaunch())
            return None
        if act.verb == "scroll_to":
            assert act.target is not None
            return (await self._scrolled_to(act.target, step)).box
        end = self._end(MAYBE_MS if step.maybe else self._patience(step))
        beside = act.target is not None and act.target.kind == "beside"
        while True:
            thing = to = None
            if act.target is not None or (act.verb == "swipe" and step.inside is not None):
                thing, to = await self._found(act, step, end)
            else:
                await self._stands_still(end)
            deed = FlowDeed(act.verb, thing, to, words, secret, act.keys, act.holding, beside, step.host)
            try:
                await self._asked_of(self.driver.do(deed), moved=True)
            except FlowTrouble as moved:
                # Nothing was done to it: it was drawn anew since it was looked at.
                if self._late(end):
                    raise _Ended(f"it never stood still: {moved}", "not_there") from None
                await self._soon()
                continue
            return None if thing is None else thing.box

    async def _found(self, act: Act, step: Step, end: float) -> tuple[FlowThing, FlowThing | None]:
        """What an act is done to, and where a drag ends, both in one look; waited for until `end`."""
        kinds = find.FIELDS if act.verb == "type" else frozenset()
        while True:
            await self._stands_still(end)
            look = await self._looked(step, end)
            try:
                if act.target is None:
                    assert step.inside is not None
                    return find.place(look.things, step.inside), None
                thing = find.one(look.things, act.target, step.inside, kinds=kinds, pressed=True)
                if thing.held and act.verb in _NEEDS_FREE:
                    raise find.NotFound(f"{find.said(act.target, step.inside)} is there and cannot be used", "held")
                to = None if act.to is None else find.one(look.things, act.to, step.inside)
                return thing, to
            except find.NotFound as missing:
                if not self._late(end):
                    await self._soon()
                    continue
                if step.maybe and missing.why in ("none", "no_place"):
                    raise _NotThere(str(missing)) from None
                saw = _saw(look) if missing.why in ("none", "no_place") else ""
                raise _Ended(f"{missing}{saw}", _WHY_MISSING[missing.why]) from None

    async def _scrolled_to(self, target: Target, step: Step) -> FlowThing:
        """Scroll down until it is seen, then up, one screenful at a time and until the screen no longer changes."""
        end = self._end(self._patience(step))
        look = await self._looked(step, end)
        for way in ("down", "up"):
            for _ in range(SCROLLS_MAX):
                try:
                    return find.one(look.things, target, step.inside)
                except find.NotFound as missing:
                    if missing.why == "several":
                        raise _Ended(str(missing), "several") from None
                await self._still()
                await self._asked_of(self.driver.do(FlowDeed("scroll_to", words=way, host=step.host)))
                end = self._end(self._patience(step))
                await self._stands_still(end)
                before, look = look, await self._looked(step, end)
                if look == before:
                    break
        if step.maybe:
            raise _NotThere(f"there is no {find.said(target, step.inside)}")
        raise _Ended(f"there is no {find.said(target, step.inside)}, scrolled to both ends{_saw(look)}", "not_there")

    # -- looking -----------------------------------------------------------------------------------------------------

    async def _waits_for(self, target: Target, step: Step) -> None:
        """Go on once this is there; pass the step over when it does not come."""
        end = self._end(MAYBE_MS)
        while True:
            look = await self._looked(step, end)
            if _there(look, Check(target), None):
                return
            if self._late(end):
                raise _NotThere(f"there is no {find.said(target)}")
            await self._soon()

    async def _seen(self, step: Step) -> None:
        """Wait until all that must be seen is, and what must be gone is, in one look."""
        only_if = step.maybe and step.act is None
        ms = MAYBE_MS if only_if and step.within_ms is None else self._patience(step)
        end = self._end(ms)
        while True:
            look = await self._looked(step, end)
            wrong = next(
                (
                    found
                    for checks, there in ((step.see, True), (step.gone, False))
                    for check in checks
                    if (found := _wrong(look, check, step.inside, there)) is not None
                ),
                None,
            )
            if wrong is None:
                return
            if self._late(end):
                if only_if:
                    raise _NotThere(wrong.why)
                saw = _saw(look) if wrong.cause == "not_seen" else ""
                raise _Ended(f"{wrong.why} within {ms / 1000:g} s{saw}", wrong.cause)
            await self._soon()

    async def _true(self, rule: str, host: Mapping[str, Carried], within_ms: int) -> None:
        """Ask the driver whether a rule holds, or its host's own step is done; asked again while there is time."""
        end = self._end(within_ms)
        while True:
            judged: FlowJudged = await self._asked_of(self.driver.check(rule, host))
            if judged.ok:
                return
            if judged.ok is None and (rule or self._late(end)):
                raise _Ended(judged.said or f"nobody can tell whether it is {rule or 'so'}", "unreadable")
            if self._late(end):
                raise _Ended(judged.said or f"it is not {rule or 'so'}", "rule" if rule else "failed")
            await self._soon()

    async def _looked(self, step: Step, end: float) -> FlowLook:
        """The screen now. One that cannot be read is asked for again until `end`."""
        while True:
            await self._still()
            try:
                return await self._within(self.driver.look(step.host))
            except FlowTrouble as trouble:
                if trouble.why not in ("unreadable", "moved") or self._late(end):
                    raise self._trouble(trouble) from None
            await self._soon()

    async def _stands_still(self, end: float) -> None:
        """Wait until the screen says it stands still -- at most until `end`: one that never does is pressed as it is,
        and what must be seen says whether that worked."""
        while not await self._asked_of(self.driver.settled()) and not self._late(end):
            await self._soon()

    # -- time, and a person ------------------------------------------------------------------------------------------

    def _ms(self, since: float) -> int:
        return round((self.player._clock() - since) * 1000)

    def _end(self, ms: int) -> float:
        """When patience of so many milliseconds is over, on a clock that stands still while it is held."""
        return self.player._clock() - self.held_s + ms / 1000

    def _late(self, end: float) -> bool:
        return self.player._clock() - self.held_s >= end

    async def _soon(self) -> None:
        await self._still()
        await self.player._sleep(LOOK_AGAIN_S)

    async def _still(self) -> None:
        """Hold while it is paused; end when it is stopped."""
        player = self.player
        if not player._go.is_set():
            since = player._clock()
            self.told(FlowEvent("paused", self.attempt))
            await player._go.wait()
            self.held_s += player._clock() - since
            self.told(FlowEvent("went_on", self.attempt))
        if player._stopped:
            raise _Ended("it was stopped", "stopped")

    # -- the driver --------------------------------------------------------------------------------------------------

    async def _within(self, asked: Awaitable[T]) -> T:
        """A driver's answer. What it raises that is no `FlowTrouble`, and no answer at all, is its going away."""
        try:
            return await asyncio.wait_for(asked, DRIVER_S)
        except FlowTrouble:
            raise
        except asyncio.TimeoutError:
            raise FlowTrouble(f"nothing answered within {DRIVER_S:g} s", "gone") from None
        except Exception as exc:
            logger.exception("a walkthrough's driver failed")
            raise FlowTrouble(f"what plays it failed: {exc}" if str(exc) else "what plays it failed", "gone") from exc

    async def _asked_of(self, asked: Awaitable[T], *, moved: bool = False) -> T:
        """A driver's answer, its trouble ending the step -- except, with `moved`, that the thing moved."""
        try:
            return await self._within(asked)
        except FlowTrouble as trouble:
            if moved and trouble.why == "moved":
                raise
            raise self._trouble(trouble) from None

    def _trouble(self, trouble: FlowTrouble) -> _Ended:
        cause: Cause = "not_there" if trouble.why == "moved" else trouble.why
        return _Ended(str(trouble), cause)

    async def _spare(self, asked: Awaitable[T]) -> T | None:
        """What is asked of the driver once all is over: whatever goes wrong with it changes no result."""
        try:
            return await self._within(asked)
        except FlowTrouble as trouble:
            logger.warning("a walkthrough's driver could not finish: %s", trouble)
            return None

    # -- words -------------------------------------------------------------------------------------------------------

    def _words(self, words: Words) -> tuple[str, bool]:
        """What is typed, and whether it holds a secret."""
        if isinstance(words, Secret):
            return self._secret(words.name), True
        return words, any(value in words for value in self.hidden.values())

    def _secret(self, name: str) -> str:
        value = self.player._secrets(name)
        if value is None:
            raise _Ended(f"nobody gave the secret {name}", "cannot")
        if value:
            self.hidden[name] = value
        return value

    def _hidden(self, text: str) -> str:
        """What is said, without a secret in it."""
        for name, value in sorted(self.hidden.items(), key=lambda item: -len(item[1])):
            text = text.replace(value, f"{{secret: {name}}}")
        return text

    def _fill(self, text: str, values: Mapping[str, Words]) -> str:
        """``{title}`` filled from the data, as often as what fills it has a name in it; ``{{title}}`` becomes
        ``{title}``."""

        def word(match: re.Match[str]) -> str:
            name = match[1]
            if name not in values:
                raise _Ended(f"nothing says what {{{name}}} is", "cannot")
            value = values[name]
            if isinstance(value, Secret):
                return self._secret(value.name)
            return self._fill(value, {key: held for key, held in values.items() if key != name})

        return _BRACKETS.sub(lambda match: word(match) if match[1] else match[0][1:-1], text)

    def _filled(self, step: Step, values: Mapping[str, Words]) -> Step:
        def thing(target: Target | None) -> Target | None:
            if target is None:
                return None
            return replace(target, name=self._fill(target.name, values), near=self._fill(target.near, values))

        def words(given: Words) -> Words:
            return given if isinstance(given, Secret) else self._fill(given, values)

        def check(one: Check) -> Check:
            target = thing(one.target)
            assert target is not None
            return replace(one, target=target, value=None if one.value is None else self._fill(one.value, values))

        act = step.act
        if act is not None:
            given = act.words if act.verb == "use" else words(act.words)
            act = replace(act, target=thing(act.target), to=thing(act.to), words=given)
        return replace(
            step,
            act=act,
            see=tuple(check(one) for one in step.see),
            gone=tuple(check(one) for one in step.gone),
            inside=thing(step.inside),
            when=thing(step.when),
            data={key: words(value) for key, value in step.data.items()},
        )


@dataclass(frozen=True)
class _Wrong:
    why: str
    cause: Cause


def _asked(step: Step) -> Iterator[str]:
    """Every word of a step its driver must know: what it does, and the host's own beside it."""
    if step.act is not None and step.act.verb != "use":
        yield step.act.verb
    yield from step.host


def _there(look: FlowLook, check: Check, inside: Target | None) -> bool:
    try:
        if not check.target.kind and not check.target.near:
            return find.reads(look.things, look.text, check.target.name, inside)
        return bool(find.every(look.things, check.target, inside))
    except find.NotFound:
        return False


def _wrong(look: FlowLook, check: Check, inside: Target | None, there: bool) -> _Wrong | None:
    """What is wrong with one thing that must be seen, or must not be; None when it is as it must be."""
    name = find.said(check.target, inside)
    if check.count is not None:
        try:
            count = len(find.every(look.things, check.target, inside))
        except find.NotFound:
            count = 0
        if (count == check.count) is there:
            return None
        if there:
            return _Wrong(f"saw {count} of {name}, not {check.count}", "not_seen")
        return _Wrong(f"still saw {count} of {name}", "still_there")
    if not check.state and check.value is None:
        if _there(look, check, inside) is there:
            return None
        return _Wrong(f"did not see {name}", "not_seen") if there else _Wrong(f"still saw {name}", "still_there")
    try:
        thing = find.one(look.things, check.target, inside)
    except find.NotFound as missing:
        if not there and missing.why in ("none", "no_place"):
            return None
        return _Wrong(str(missing), "not_seen" if missing.why in ("none", "no_place") else _WHY_MISSING[missing.why])
    right, now = _stands(thing, check)
    if right is None:
        return _Wrong(f"{name} does not say whether it is {check.state}", "unreadable")
    if right is there:
        return None
    return _Wrong(f"{name} is {now}", "not_seen" if there else "still_there")


def _stands(thing: FlowThing, check: Check) -> tuple[bool | None, str]:
    """Whether a thing is as a check says, None when it does not tell; and how it is."""
    if check.value is not None:
        held = thing.value if thing.value is not None else ""
        if not find.is_named(held, check.value):
            return False, f"“{held}”, not “{check.value}”" if held else f"empty, not “{check.value}”"
    if not check.state:
        return True, f"“{check.value}”"
    now, words = (thing.held, ("held", "free")) if check.state in ("held", "free") else (thing.on, ("on", "off"))
    if check.state == "chosen":
        words = ("chosen", "not chosen")
    if now is None:
        return None, ""
    return now is (check.state == words[0]), words[0] if now else words[1]


def _saw(look: FlowLook) -> str:
    """What was there instead, for a message: the names of what stands in front."""
    names = [find.named(replace(thing, box=None)) for thing in look.things if thing.covered is None and thing.name]
    names = list(dict.fromkeys(names))
    if not names:
        return "; saw nothing with a name"
    more = f" and {len(names) - SAW_MAX} more" if len(names) > SAW_MAX else ""
    return f"; saw {', '.join(names[:SAW_MAX])}{more}"


def said(step: Step) -> str:
    """What a step does, in words."""
    parts: list[str] = []
    act = step.act
    if act is not None:
        words = (
            f"the secret {act.words.name}" if isinstance(act.words, Secret) else f"“{act.words}”" if act.words else ""
        )
        done = [act.verb.replace("_", " "), "" if act.verb == "swipe" else words, *act.keys]
        if act.verb == "swipe":
            done.append(str(act.words))
        if act.target is not None:
            done += ["into" if act.verb == "type" else "", _name(act.target)]
        if act.to is not None:
            done += ["to", _name(act.to)]
        if act.holding:
            done += ["holding", act.holding]
        parts.append(" ".join(word for word in done if word))
    for verb, checks in (("see", step.see), ("gone", step.gone)):
        parts += [f"{verb} {_name(check.target)}{_more(check)}" for check in checks]
    if not parts:
        parts += list(step.host) or ["nothing"]
    where = f", in {_name(step.inside)}" if step.inside is not None else ""
    return ", ".join(parts) + where


def _name(target: Target) -> str:
    return ("beside " if target.kind == "beside" else "") + find.said(target)


def _more(check: Check) -> str:
    said = [f"is {check.state}"] if check.state else []
    said += [f"holds “{check.value}”"] if check.value is not None else []
    said += [f"{check.count} times"] if check.count is not None else []
    return f" ({', '.join(said)})" if said else ""
