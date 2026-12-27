# SPDX-License-Identifier: Apache-2.0
"""What the player and a driver say to each other, as plain values.

A **driver** (`sim_mirror.seams.FlowDriver`) reaches one target: a device, a page in a browser, anything with a screen.
It says what is there and does what it is told. It judges nothing: what a step means, which of several things is meant
and whether what must be seen is seen is the player's (`flows.player`), so every target is judged alike.

Nothing here knows a device.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from sim_mirror.flows.model import Carried

#: Where something is, in the target's own points: left, top, width, height.
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class FlowThing:
    """One thing on the screen, as a person could name it."""

    #: What it is, in a walkthrough's words (`flows.schema.KINDS`): ``button``, ``field``, ``text``, ``dialog``.
    kind: str
    #: Its whole name, never cut.
    name: str = ""
    #: What it holds, such as a field's text; None when it holds nothing, or does not say.
    value: str | None = None
    #: Its accessibility identifier, or whatever else names it to a program.
    id: str = ""
    box: Box | None = None
    #: Whether it is on -- a switch, a box to tick -- or the one chosen: a tab, a row. None when nothing says.
    on: bool | None = None
    #: Whether it is held back: shown, and not to be pressed now. None when nothing says.
    held: bool | None = None
    #: What is in front of it, so that a press would land on that; None when nothing is.
    covered: str | None = None
    #: The place of the thing it is in, in the same `FlowLook.things`; None when nothing says, and then what lies within
    #: a thing's edges counts as in it.
    inside: int | None = None
    #: All that is read in it, where its driver can say: a sentence that stands in several pieces.
    text: str = ""
    #: What its driver knows it by. The player only hands it back.
    key: object = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class FlowLook:
    """What is on the screen now. Later things stand in front of earlier ones."""

    things: tuple[FlowThing, ...] = ()
    #: All that is read on the screen, where the driver can say. Words to be seen may then stand anywhere in it; without
    #: it they are a thing's whole name.
    text: str = ""


@dataclass(frozen=True)
class FlowDeed:
    """One thing to do, once: every name in it has been found and every word filled in."""

    #: ``press``, ``type``, ``open`` … (`flows.schema.ACTS`), except ``use`` and ``relaunch``.
    verb: str
    #: The thing it is done to, as the last look gave it. None for the whole screen, or where the keyboard is.
    thing: FlowThing | None = None
    #: Where a drag ends.
    to: FlowThing | None = None
    #: What is typed or opened; where a swipe goes: ``left``, ``right``, ``up``, ``down``, ``back``. For ``scroll_to``
    #: it is ``down`` or ``up``, and one screenful is asked for at a time.
    words: str = field(default="", repr=False)
    #: Whether `words` holds a secret: typed, and never written anywhere.
    secret: bool = False
    keys: tuple[str, ...] = ()
    #: A key, or ``right`` for the other mouse button, held meanwhile.
    holding: str = ""
    #: Press beside the thing and not on it, which puts a small window away.
    beside: bool = False
    #: What stands beside the step in the host's own words.
    host: Mapping[str, Carried] = field(default_factory=dict)


@dataclass(frozen=True)
class FlowJudged:
    """What a driver answers when it is asked whether something is true."""

    #: None when it cannot tell, which is never counted as true.
    ok: bool | None
    #: What it saw, for whoever reads the result.
    said: str = ""


#: Why something could not be done:
#:
#: * ``moved`` -- the thing is not where the last look had it. Nothing was done; the player looks again.
#: * ``failed`` -- it was tried and did not work: the target itself is at fault.
#: * ``unreadable`` -- the screen cannot be read now. The player asks again while there is time.
#: * ``cannot`` -- this driver, or this target, cannot do it at all.
#: * ``no_device`` -- there is nothing to play on, or nobody chose it.
#: * ``person`` -- a person took over.
#: * ``gone`` -- the target or what reaches it went away.
Trouble = Literal["moved", "failed", "unreadable", "cannot", "no_device", "person", "gone"]


class FlowTrouble(Exception):
    """What a driver raises. Anything else it raises counts as ``gone``."""

    def __init__(self, message: str, why: Trouble = "failed") -> None:
        super().__init__(message)
        self.why: Trouble = why
