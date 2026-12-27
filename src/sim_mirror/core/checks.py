# SPDX-License-Identifier: Apache-2.0
"""What must be on the screen, or must not be: judged once, for a walkthrough and for an agent's step alike.

`wrong` says what is wrong with one check in one look, in words that say what was there instead. The player
(`flows.player`) asks it of what a walkthrough says; `sim_act` of what stands beside a step:

    {"tap": {"button": "Save"}, "expect": [{"see": "Saved", "within": "3s"}, {"gone": {"dialog": "Rename"}}]}

A check is one of ``see``, ``gone``, ``on``, ``off`` and ``disabled``, each with what it is asked of -- words, for a
whole name or value, or a kind and a name (`actions.by_name`) -- or ``count`` or ``value`` with ``of``. ``within`` is
how long it may take, `WITHIN_MS` when it does not say. `expected` reads them, and refuses what is no such thing.

`Checker` looks again and again until every check holds in one look, or one has had its time. A screen that cannot be
read is read again until then: only one that never reads leaves a check that nobody can judge, which is no pass and says
so. Nothing here presses anything.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

from sim_mirror.core import find
from sim_mirror.core.codes import Code
from sim_mirror.flows.driver import FlowLook, FlowThing
from sim_mirror.flows.model import Check, Target
from sim_mirror.flows.schema import DURATION
from sim_mirror.perception.settle import POLL_S
from sim_mirror.perception.wait import DEFAULT_TIMEOUT_MS, TIMEOUT_MS
from sim_mirror.validation import Invalid

#: How many things a failed look names.
SAW_MAX = 12
#: How long a step's check may take when it does not say: as long as a wait.
WITHIN_MS = DEFAULT_TIMEOUT_MS
#: The most checks beside one step.
CHECKS_MAX = 10
COUNT_MAX = 1000
#: The checks of one thing, each with the state it asks for.
STATES: Mapping[str, str] = {"see": "", "gone": "", "on": "on", "off": "off", "disabled": "held"}
#: Those that say something of what ``of`` names.
OF = ("count", "value")
SHAPE = (
    'a check is {"see": T}, {"gone": T}, {"on": T}, {"off": T}, {"disabled": T}, {"count": 3, "of": T} or '
    '{"value": "Milk", "of": T}, with "within" such as "3s"'
)

_REF = re.compile(r"\Ae\d+\Z")

#: Why a check does not hold, as the word a walkthrough's result has for it.
Cause = Literal["not_seen", "still_there", "not_there", "several", "covered", "unreadable"]
#: What a thing that is not found is to a result.
WHY_MISSING: Mapping[find.Missing, Literal["not_there", "several", "covered"]] = {
    "held": "not_there",
    "none": "not_there",
    "several": "several",
    "covered": "covered",
    "no_place": "not_there",
}


@dataclass(frozen=True)
class Wrong:
    """Why a check does not hold."""

    why: str
    cause: Cause


def there(look: FlowLook, check: Check, inside: Target | None) -> bool:
    try:
        if not check.target.kind and not check.target.near:
            return find.reads(look.things, look.text, check.target.name, inside)
        return bool(find.every(look.things, check.target, inside))
    except find.NotFound:
        return False


def wrong(look: FlowLook, check: Check, inside: Target | None, wanted: bool) -> Wrong | None:
    """What is wrong with one thing that must be seen, or must not be; None when it is as it must be."""
    name = find.said(check.target, inside)
    if check.count is not None:
        try:
            count = len(find.every(look.things, check.target, inside))
        except find.NotFound:
            count = 0
        if (count == check.count) is wanted:
            return None
        if wanted:
            return Wrong(f"saw {count} of {name}, not {check.count}", "not_seen")
        return Wrong(f"still saw {count} of {name}", "still_there")
    if not check.state and check.value is None:
        if there(look, check, inside) is wanted:
            return None
        return Wrong(f"did not see {name}", "not_seen") if wanted else Wrong(f"still saw {name}", "still_there")
    try:
        thing = find.one(look.things, check.target, inside)
    except find.NotFound as missing:
        if not wanted and missing.why in ("none", "no_place"):
            return None
        return Wrong(str(missing), "not_seen" if missing.why in ("none", "no_place") else WHY_MISSING[missing.why])
    right, now = _stands(thing, check)
    if right is None:
        return Wrong(f"{name} does not say whether it is {check.state}", "unreadable")
    if right is wanted:
        return None
    return Wrong(f"{name} is {now}", "not_seen" if wanted else "still_there")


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


def saw(look: FlowLook) -> str:
    """What was there instead, for a message: the names of what stands in front."""
    names = [find.named(replace(thing, box=None)) for thing in look.things if thing.covered is None and thing.name]
    names = list(dict.fromkeys(names))
    if not names:
        return "; saw nothing with a name"
    more = f" and {len(names) - SAW_MAX} more" if len(names) > SAW_MAX else ""
    return f"; saw {', '.join(names[:SAW_MAX])}{more}"


# -- beside an agent's step --------------------------------------------------------------------------------------------

#: How a target is read: its kind and name, and what it stands in (`actions.by_name`).
Named = Callable[[Mapping[str, Any]], "tuple[Target, Target | None]"]


@dataclass(frozen=True)
class Expected:
    """One check beside a step."""

    check: Check
    #: Whether it must hold, rather than must not.
    wanted: bool
    inside: Target | None
    within_s: float

    def said(self) -> str:
        """What it asks for, in words."""
        name, check = find.said(self.check.target, self.inside), self.check
        if check.count is not None:
            return f"{check.count} of {name}"
        if check.value is not None:
            return f"{name} holding “{check.value}”"
        if check.state:
            return f"{name} {'disabled' if check.state == 'held' else check.state}"
        return name if self.wanted else f"{name} gone"


def _within(value: object) -> float:
    if value is None:
        return WITHIN_MS / 1000
    match = DURATION.match(str(value)) if isinstance(value, str | int) and not isinstance(value, bool) else None
    ms = int(match[1]) * {"s": 1000, "m": 60_000}.get(match[2] or "ms", 1) if match is not None else 0
    low, high = TIMEOUT_MS
    if not low <= ms <= high:
        raise Invalid(f'within is how long, such as "3s" or "500ms": from {low} ms to {high // 1000} s')
    return ms / 1000


def _one(value: object, named: Named) -> Expected:
    kinds = [key for key in (*STATES, *OF) if isinstance(value, dict) and key in value]
    if not isinstance(value, dict) or len(kinds) != 1:
        raise Invalid(SHAPE)
    kind = kinds[0]
    allowed = (kind, "within", *(("of",) if kind in OF else ()))
    extra = sorted(str(key) for key in value if key not in allowed)
    if extra:
        raise Invalid(f"{kind} does not take {json.dumps(extra[0])}; {SHAPE}")
    asked = value.get("of") if kind in OF else value[kind]
    if isinstance(asked, str) and _REF.match(asked):
        raise Invalid(f'{kind} takes a name, not a ref like "{asked}", which is good only until the screen changes')
    if isinstance(asked, str) and asked.strip():
        target, inside = Target(asked), None
    elif isinstance(asked, dict):
        target, inside = named(asked)
    else:
        raise Invalid(f'{kind} says what it is asked of: words, or a kind and a name like {{"button": "Save"}}')
    check = Check(target, STATES.get(kind, ""))
    if kind == "count":
        count = value["count"]
        if not isinstance(count, int) or isinstance(count, bool) or not 0 <= count <= COUNT_MAX:
            raise Invalid(f"count is how many there must be, from 0 to {COUNT_MAX}")
        check = replace(check, count=count)
    elif kind == "value":
        if not isinstance(value["value"], str):
            raise Invalid("value is the text it must hold")
        check = replace(check, value=value["value"])
    return Expected(check, kind != "gone", inside, _within(value.get("within")))


def expected(value: object, named: Named) -> tuple[Expected, ...]:
    """What a step's ``expect`` asks: one check or a list of them. Raises `Invalid` with what would do."""
    listed = value if isinstance(value, list) else [value]
    if not 1 <= len(listed) <= CHECKS_MAX:
        raise Invalid(f"expect takes 1 to {CHECKS_MAX} checks")
    return tuple(_one(one, named) for one in listed)


@dataclass(frozen=True)
class Checked:
    """What came of a step's checks: the words for its line, and -- when they did not hold -- the code for a script."""

    said: str
    code: Code | None = None


class Checker:
    def __init__(
        self,
        *,
        look: Callable[[], Awaitable[FlowLook]],
        clock: Callable[[], float],
        sleep: Callable[[float], Awaitable[None]],
        unreadable: tuple[type[BaseException], ...],
    ) -> None:
        """`unreadable` are the errors a look that could not read the screen raises."""
        self._look = look
        self._clock = clock
        self._sleep = sleep
        self._unreadable = unreadable

    async def run(self, checks: tuple[Expected, ...], *, until: float) -> Checked:
        """Look until every check holds, giving up by `until` whatever each may take."""
        began = self._clock()
        while True:
            look: FlowLook | None = None
            failure: BaseException | None = None
            try:
                look = await self._look()
            except self._unreadable as exc:
                failure = exc
            took = self._clock() - began
            wrongs = [(one, None if look is None else wrong(look, one.check, one.inside, one.wanted)) for one in checks]
            wrongs = [(one, bad) for one, bad in wrongs if look is None or bad is not None]
            if not wrongs:
                return Checked(f"{', '.join(one.said() for one in checks)}: so after {round(took * 1000)}ms")
            late = next((found for found in wrongs if took >= found[0].within_s or self._clock() >= until), None)
            if late is not None:
                return self._failed(*late, look, failure, took)
            await self._sleep(POLL_S)

    @staticmethod
    def _failed(
        one: Expected, bad: Wrong | None, look: FlowLook | None, failure: BaseException | None, took: float
    ) -> Checked:
        """What is said of a check whose time is up: what was there instead, or that nobody can tell."""
        within = f"within {min(one.within_s, took):.3g} s"
        if look is None or bad is None:
            said = f"nobody can tell whether there is {one.said()}: the screen could not be read {within}"
            return Checked(f"{said}: {failure}", "unreadable")
        shown = saw(look) if bad.cause in ("not_seen", "not_there") else ""
        return Checked(f"{bad.why} {within}{shown}", "unreadable" if bad.cause == "unreadable" else "not_met")
