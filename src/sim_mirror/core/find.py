# SPDX-License-Identifier: Apache-2.0
"""Finding one thing on a screen by its whole name and its kind: things in, one thing or a refusal out.

* **The whole name.** ``Save`` is not ``Save as``. A name that ends in ``…`` is how the name begins. White space and the
  two ways to write an accented letter do not matter; capitals do.
* **Two that match are refused**, with both named: a guess that is right today presses the wrong one tomorrow. ``near``
  or ``in`` says which, or ``nth`` for whoever asks for it.
* **What something else is in front of is left out**, since a touch would land on that.

Nothing here knows a device, and nothing here reads a screen.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Collection, Mapping, Sequence
from typing import Literal

from sim_mirror.flows.driver import Box, FlowThing
from sim_mirror.flows.model import Target

#: Kinds that go by several names: what one reader calls a row another calls a cell.
_ALIKE: Mapping[str, frozenset[str]] = {
    "field": frozenset({"field", "textbox", "search", "secure", "combobox"}),
    "textbox": frozenset({"field", "textbox", "search", "secure", "combobox"}),
    "text": frozenset({"text", "heading"}),
    "row": frozenset({"row", "cell", "listitem"}),
    "cell": frozenset({"row", "cell", "listitem"}),
    "listitem": frozenset({"row", "cell", "listitem"}),
    "dialog": frozenset({"dialog", "alert"}),
    "combobox": frozenset({"combobox", "picker"}),
    "switch": frozenset({"switch", "checkbox"}),
    "checkbox": frozenset({"switch", "checkbox"}),
}
#: Kinds words are written into.
FIELDS = _ALIKE["field"]
#: Kinds that only say something or only hold others: pressed by their name alone when nothing better has it.
QUIET = frozenset(
    {"text", "heading", "image", "group", "region", "main", "navigation", "toolbar", "tabpanel", "list", "tree",
     "table", "menu", "dialog", "alert"}
)  # fmt: skip
#: Windows of which the one in front is meant when no name says which.
_IN_FRONT = frozenset({"dialog", "alert", "menu"})
#: How many of those that match a refusal names.
NAMED_MAX = 6

Missing = Literal["none", "several", "covered", "held", "no_place"]


class NotFound(Exception):
    """No one thing is meant: there is none, there are several, something is in front of it, or it is held back."""

    def __init__(self, message: str, why: Missing, alike: Sequence[FlowThing] = ()) -> None:
        super().__init__(message)
        self.why = why
        #: Those that match, when they are why.
        self.alike = tuple(alike)


def plain(words: str) -> str:
    """Words as they are compared: composed letters, and one space for any white space."""
    return " ".join(unicodedata.normalize("NFC", words).split())


def is_named(name: str, wanted: str) -> bool:
    """Whether this is the whole name wanted, or begins as one that ends in ``…`` says."""
    name, wanted = plain(name), plain(wanted)
    if wanted.endswith("…") and len(wanted) > 1:
        return name.startswith(wanted[:-1].rstrip())
    return name == wanted


def said(target: Target, inside: Target | None = None) -> str:
    """How a message names what is looked for: ``button “Save” in the dialog “New note”``."""
    parts = [target.kind if target.kind and target.kind != "beside" else "", f"“{target.name}”" if target.name else ""]
    found = " ".join(part for part in parts if part) or "anything"
    if target.near:
        found += f" near “{target.near}”"
    if target.nth is not None:
        found += f", number {target.nth}"
    return f"{found} in {said(inside)}" if inside is not None else found


def named(thing: FlowThing) -> str:
    """How a message names a thing there is."""
    words = thing.name or ("" if thing.kind == "secure" else thing.value) or thing.id
    box = thing.box
    where = "" if box is None else f" at {round(box[0] + box[2] / 2)},{round(box[1] + box[3] / 2)}"
    return f"{thing.kind} “{words}”{where}" if words else f"{thing.kind}{where}"


def every(things: Sequence[FlowThing], target: Target, inside: Target | None = None) -> list[FlowThing]:
    """Everything that matches, covered or not. `NotFound` only when there is no such place as `inside`."""
    among = range(len(things)) if inside is None else _in(things, _place(things, inside))
    return [things[index] for index in among if _is(things[index], target)]


def one(
    things: Sequence[FlowThing],
    target: Target,
    inside: Target | None = None,
    *,
    kinds: Collection[str] = (),
    pressed: bool = False,
) -> FlowThing:
    """The one thing meant, or `NotFound` with why. `kinds` are those that count while the target names none;
    `pressed` leaves out what only speaks while something with the same name can be pressed."""
    found = every(things, target, inside)
    if not target.kind:
        if kinds:
            found = [thing for thing in found if thing.kind in kinds]
        elif pressed:
            found = [thing for thing in found if thing.kind not in QUIET] or found
    free = [thing for thing in found if thing.covered is None]
    if found and not free:
        raise NotFound(f"{said(target, inside)} is covered by {found[0].covered}", "covered", found)
    if target.near and len(free) > 1:
        free = _near(things, free, target.near)
    if target.nth is not None:
        if len(free) < target.nth:
            raise NotFound(f"there are only {len(free)} of {said(Target(target.name, target.kind), inside)}", "none")
        return free[target.nth - 1]
    if len(free) > 1 and not target.name and target.kind in {*_IN_FRONT, "beside"}:
        return free[-1]
    if len(free) > 1:
        shown = ", ".join(named(thing) for thing in free[:NAMED_MAX])
        more = f" and {len(free) - NAMED_MAX} more" if len(free) > NAMED_MAX else ""
        raise NotFound(f"{len(free)} things are {said(target, inside)}: {shown}{more}", "several", free)
    if not free:
        raise NotFound(f"there is no {said(target, inside)}", "none")
    return free[0]


def place(things: Sequence[FlowThing], inside: Target) -> FlowThing:
    """The one place `inside` names: by its name, or by one thing in it that has the name."""
    return things[_place(things, inside)]


def reads(things: Sequence[FlowThing], text: str, words: str, inside: Target | None = None) -> bool:
    """Whether these words are read: they are a thing's whole name or value, or -- where a driver says all that is read,
    in `text` or in the place's own -- they stand in it as whole words."""
    target = Target(words)
    if inside is None:
        return bool(every(things, target)) or _stands(text, words)
    at = _place(things, inside)
    return any(_is(things[index], target) for index in _in(things, at)) or _stands(things[at].text, words)


def _stands(text: str, words: str) -> bool:
    text, words = plain(text), plain(words).removesuffix("…").rstrip()
    at = text.find(words) if words else -1
    while at != -1:
        before, after = text[at - 1 : at], text[at + len(words) : at + len(words) + 1]
        if not (before.isalnum() and words[0].isalnum()) and not (after.isalnum() and words[-1].isalnum()):
            return True
        at = text.find(words, at + 1)
    return False


def _is(thing: FlowThing, target: Target) -> bool:
    if target.kind == "id":
        return bool(thing.id) and is_named(thing.id, target.name)
    if target.kind and target.kind != "beside" and thing.kind not in _ALIKE.get(target.kind, {target.kind}):
        return False
    if target.kind == "beside" and thing.kind not in _IN_FRONT:
        return False
    if not target.name:
        return True
    # By its value only for want of a kind, or of a name of its own: a field goes by its label, not by what is in it.
    held = thing.value if thing.value is not None and (not target.kind or not thing.name) else ""
    return is_named(thing.name, target.name) or is_named(held, target.name)


def _place(things: Sequence[FlowThing], inside: Target) -> int:
    """The thing everything is looked for in: by its name, or by one thing in it that has the name -- a row is known by
    what stands in it."""
    kind = Target("", inside.kind)
    of_kind = [index for index, thing in enumerate(things) if _is(thing, kind)] if inside.kind else []
    own = [index for index, thing in enumerate(things) if _is(thing, inside)]
    holding = [
        index for index in of_kind if any(_is(things[other], Target(inside.name)) for other in _in(things, index))
    ]
    if not inside.kind:
        # Words say where, not what: the row or the group they stand in.
        own = list(dict.fromkeys(index if _in(things, index) else _around(things, index) for index in own))
    found = own or holding
    if inside.near and len(found) > 1:
        near = _near(things, [things[index] for index in found], inside.near)
        found = [index for index in found if any(things[index] is thing for thing in near)]
    if inside.nth is not None:
        found = found[inside.nth - 1 : inside.nth]
    if not found:
        raise NotFound(f"there is no {said(inside)} to look in", "no_place")
    if len(found) > 1 and (inside.name or inside.kind not in _IN_FRONT):
        # One in another -- a list in a list -- is the inner one; two beside each other are two.
        inner = [index for index in found if not any(other in _in(things, index) for other in found)]
        if len(inner) > 1:
            shown = ", ".join(named(things[index]) for index in inner[:NAMED_MAX])
            raise NotFound(f"{len(inner)} places are {said(inside)}: {shown}", "several", [things[i] for i in inner])
        found = inner
    return found[-1]


def _in(things: Sequence[FlowThing], place: int) -> list[int]:
    """The places of everything in this thing."""
    found: list[int] = []
    for index, thing in enumerate(things):
        if index == place:
            continue
        if thing.inside is None:
            if _within(thing.box, things[place].box):
                found.append(index)
            continue
        at: int | None = thing.inside
        seen = {index}
        while at is not None and at != place and at not in seen and 0 <= at < len(things):
            seen.add(at)
            at = things[at].inside
        if at == place:
            found.append(index)
    return found


def _around(things: Sequence[FlowThing], index: int) -> int:
    """What this thing stands in together with something else; itself when it stands alone."""
    at: int | None = things[index].inside
    if at is not None:
        return next((out for out in _out(things, index) if len(_in(things, out)) > 1), index)
    boxes = [
        (thing.box[2] * thing.box[3], place)
        for place, thing in enumerate(things)
        if place != index
        and thing.box is not None
        and _within(things[index].box, thing.box)
        and len(_in(things, place)) > 1
    ]
    return min(boxes)[1] if boxes else index


def _within(box: Box | None, around: Box | None) -> bool:
    if box is None or around is None or box == around or box[2] * box[3] > around[2] * around[3]:
        return False
    x, y = box[0] + box[2] / 2, box[1] + box[3] / 2
    return around[0] <= x <= around[0] + around[2] and around[1] <= y <= around[1] + around[3]


def _near(things: Sequence[FlowThing], found: Sequence[FlowThing], words: str) -> list[FlowThing]:
    """Those that stand nearest these words. Two as near stay two, and none is near words that are not there."""
    marks = [index for index, thing in enumerate(things) if _is(thing, Target(words)) or _stands(thing.text, words)]
    if not marks:
        raise NotFound(f"there is no “{words}” for it to be near", "none")
    place = {id(thing): index for index, thing in enumerate(things)}
    far = [min(_apart(things, place[id(thing)], mark) for mark in marks) for thing in found]
    least = min(far)
    return [thing for thing, apart in zip(found, far, strict=True) if apart == least]


def _apart(things: Sequence[FlowThing], one: int, other: int) -> tuple[int, float]:
    """How far two things are apart: how many steps out until both are in one, then the way between their middles."""
    steps = 0
    if things[one].inside is not None or things[other].inside is not None:
        around = [other, *_out(things, other)]
        steps = next((step for step, at in enumerate([one, *_out(things, one)]) if at in around), len(things))
    a, b = things[one].box, things[other].box
    if a is None or b is None:
        return steps, 0.0
    # Up and down counts more than along: what stands beside words is in their row.
    across, down = abs(a[0] + a[2] / 2 - b[0] - b[2] / 2), abs(a[1] + a[3] / 2 - b[1] - b[3] / 2)
    return steps, round(across + 4 * down, 1)


def _out(things: Sequence[FlowThing], index: int) -> list[int]:
    """The things this one is in, from the nearest out."""
    found: list[int] = []
    at = things[index].inside
    while at is not None and at not in found and 0 <= at < len(things):
        found.append(at)
        at = things[at].inside
    return found
