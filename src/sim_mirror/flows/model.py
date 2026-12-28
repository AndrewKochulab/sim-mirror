# SPDX-License-Identifier: Apache-2.0
"""What a walkthrough says, as plain values: `read` makes one from a file's text, and `write` a file's text from one.

Every value is immutable and compares by what it says. The line a step stands on is carried for messages and left out of
the comparison: a step that moved down a line is the same step.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

#: What a host's own key holds: text, a list or a mapping of the same, exactly as the file has it. YAML's numbers and
#: `true` stay text: SimMirror does not judge what it does not know.
Carried = str | list["Carried"] | dict[str, "Carried"]

NOTHING: Mapping[str, Carried] = {}


@dataclass(frozen=True)
class Secret:
    """A secret by its name: ``{secret: PASSWORD}``. Its value is never in a file; whoever plays it is asked for it."""

    name: str


#: Words a step types, or a row fills in: text, in which ``{title}`` is filled from the data, or a secret's name.
Words = str | Secret


@dataclass(frozen=True)
class Target:
    """One thing on the screen, by its whole name and its kind."""

    #: Its whole name; one that ends in ``…`` is how the name begins. Empty for the only one of its kind.
    name: str
    #: What it is: ``button``, ``field``, ``dialog`` (`schema.KINDS`); empty for whatever has the name.
    kind: str = ""
    #: Words it stands beside, to say which of several.
    near: str = ""
    #: Which of several, from 1. Only when asked: two that match are a fault otherwise.
    nth: int | None = None


@dataclass(frozen=True)
class Check:
    """What must be seen, or must not be."""

    target: Target
    #: ``on``, ``off``, ``chosen``, ``held``, ``free`` (`schema.STATES`); empty when being there is enough.
    state: str = ""
    #: How many of it there must be; None when one is enough.
    count: int | None = None
    #: What it must hold, such as a field's text; None when that does not matter.
    value: str | None = None


@dataclass(frozen=True)
class Act:
    """What a step does."""

    #: ``press``, ``type``, ``open`` … (`schema.ACTS`).
    verb: str
    #: What it is done to: the thing pressed, the field typed into, what a drag begins at.
    target: Target | None = None
    #: Where a drag ends.
    to: Target | None = None
    #: What is typed, opened or used: an address, a part's name, a swipe's direction, a picture's name.
    words: Words = ""
    #: The keys pressed, one after another.
    keys: tuple[str, ...] = ()
    #: A key or ``right`` (the other mouse button) held meanwhile.
    holding: str = ""


@dataclass(frozen=True)
class Step:
    """One step: what is done, then what must be seen because of it. Either may be missing, never both -- unless the
    step is a host's own."""

    act: Act | None = None
    see: tuple[Check, ...] = ()
    gone: tuple[Check, ...] = ()
    #: Where all of it is: the dialog, the row, the part of the screen.
    inside: Target | None = None
    #: How long what must be seen may take; None for the player's own patience.
    within_ms: int | None = None
    #: The step is played only while this is on the screen. `maybe` is the shorter form: only if its own thing is there.
    when: Target | None = None
    maybe: bool = False
    #: The places it is played on, when not on all of them.
    only: tuple[str, ...] = ()
    #: Why it is as it is, for whoever reads the file.
    why: str = ""
    #: For the part a step uses: the data it is given.
    data: Mapping[str, Words] = field(default_factory=dict)
    #: What only the host understands.
    host: Mapping[str, Carried] = field(default_factory=dict)
    #: The line it begins on.
    line: int = field(default=0, compare=False, repr=False)


@dataclass(frozen=True)
class Part:
    """Steps with a name, used by ``use``: written in the file, or in a file of their own beside it."""

    name: str
    steps: tuple[Step, ...] = ()
    #: What it takes, each with what it is when nobody says; None for what must be given.
    data: Mapping[str, Words | None] = field(default_factory=dict)
    #: The file it is in, from this one's folder; empty when its steps are here. Whoever opens it keeps it inside the
    #: folder walkthroughs may be read from.
    file: str = ""


@dataclass(frozen=True)
class Needs:
    """How the device must be before the first step. Everything is put back afterwards."""

    #: ``clean`` for the app as just installed, ``keep`` for as it is; any other name is a state that was kept.
    state: str = ""
    #: What the app may use: ``{"notifications": "allow"}``.
    permissions: Mapping[str, str] = field(default_factory=dict)
    language: str = ""
    region: str = ""
    place: str = ""
    #: Pictures in its library, as files from this one's folder.
    photos: tuple[str, ...] = ()
    #: ``dark`` or ``light``.
    appearance: str = ""
    text_size: str = ""
    #: ``none`` or ``slow``.
    network: str = ""
    #: What a push message to the app says, or a ``.json`` or ``.apns`` file from this one's folder with all of it.
    push: str = ""


@dataclass(frozen=True)
class Row:
    """One set of data the whole walkthrough is played with."""

    #: What a result is called by; empty when it goes by its place in the file.
    name: str
    data: Mapping[str, Words] = field(default_factory=dict)


@dataclass(frozen=True)
class Walkthrough:
    name: str
    steps: tuple[Step, ...]
    #: What it is known by for ever, also when its name changes. Empty for a file that has none yet.
    id: str = ""
    app: str = ""
    #: The places it is played on; empty for wherever it is asked to.
    on: tuple[str, ...] = ()
    needs: Needs = field(default_factory=Needs)
    data: Mapping[str, Words] = field(default_factory=dict)
    rows: tuple[Row, ...] = ()
    #: What is true after every step (`schema.RULES`).
    always: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    #: How often it is tried again after it failed. One that passes then is flaky, never passed.
    retry: int = 0
    parts: Mapping[str, Part] = field(default_factory=dict)
    #: Why it is there, for whoever reads the file.
    why: str = ""
    version: int = 1
    host: Mapping[str, Carried] = field(default_factory=dict)


@dataclass(frozen=True, order=True)
class Fault:
    """One thing a file has wrong, with its line."""

    line: int
    message: str
    #: The file the line is in, when it is that of a part, from the walkthrough's folder; empty for its own.
    file: str = ""

    def __str__(self) -> str:
        return f"{self.file}, line {self.line}: {self.message}" if self.file else f"Line {self.line}: {self.message}"


class WalkthroughFault(ValueError):
    """A file that is not played: not one step of it, however few of its lines are wrong."""

    def __init__(self, faults: tuple[Fault, ...], *, newer: bool = False) -> None:
        super().__init__("\n".join(str(fault) for fault in faults))
        self.faults = faults
        #: It was made for a newer version than this one reads: nothing in it is wrong, and it is not read in part.
        self.newer = newer
