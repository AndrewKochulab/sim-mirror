# SPDX-License-Identifier: Apache-2.0
"""From the files that were read to what is played: the parts that stand in files of their own, one play for each row of
data, and the walkthroughs somebody chose by their tags.

A part's file is a walkthrough's file, so it is read, checked and played by itself like any other. Used as a part it
gives its `steps`, its `data` and its `parts`; its app, its rows, its tags and what it needs count only when it is
played by itself. What fills its steps is its own data, then what the step says that uses it, as for a part written in
the file. A name nothing fills is a fault here, before anything is played.

The same files give the same steps each time: nothing is drawn by lot, and everything keeps the order it has in its
file.

Nothing here knows a device, and only `read_beside` opens a file.
"""

from __future__ import annotations

import os
import posixpath
import stat
from collections import deque
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from graphlib import CycleError, TopologicalSorter
from itertools import count
from pathlib import Path
from typing import TypeVar

from sim_mirror.flows.model import Fault, Part, Row, Step, Walkthrough, WalkthroughFault, Words
from sim_mirror.flows.read import (
    CHARS_MAX,
    FAULTS_MAX,
    GIVEN,
    PLACEHOLDER,
    decoded,
    one_of,
    places,
    read_walkthrough,
    words_in,
)

#: How many files the parts of one walkthrough may stand in.
FILES_MAX = 100
#: How many letters those files may have together. Reading takes time, and a few files can name very many parts.
LETTERS_MAX = 1_000_000
#: How many names one part may leave to whoever uses it, those of the parts it uses counted.
ASKS_MAX = 100
#: The most of a part's file that is read: one of as many letters as a walkthrough may have is never longer.
BYTES_MAX = 4 * CHARS_MAX + 3

K = TypeVar("K")
#: Answers what is in a part's file, by its name from the walkthrough's folder: ``parts/sign-in.yaml``. It raises
#: OSError for one that cannot be read, or may not be.
ReadPart = Callable[[str], str | bytes]


# -- Parts in files of their own ---------------------------------------------------------------------------------------


def read_beside(walkthrough: Path, *, within: Path | None = None) -> ReadPart:
    """Read the parts of the walkthrough in this file, and nothing outside `within`: its own folder when nobody says.
    A link is followed first, so one that leads out of there is refused too."""
    folder = walkthrough.parent
    allowed = (within if within is not None else folder).resolve()

    def read(name: str) -> bytes:
        try:
            path = (folder / name).resolve()
        except (RuntimeError, ValueError) as error:  # links in a circle; a name no file can have
            raise OSError("no file can be there") from error
        if not path.is_relative_to(allowed):
            raise PermissionError("it is outside the folder walkthroughs are read from")
        # Not to wait for ever on what is no file, such as a pipe.
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        with open(os.open(path, flags), "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise OSError("it is not a file")
            found = file.read(BYTES_MAX + 1)
        if len(found) > BYTES_MAX:
            raise OSError(f"it is longer than {CHARS_MAX:,} letters")
        return found

    return read


def expand_walkthrough(
    walkthrough: Walkthrough, read: ReadPart, *, host: Collection[str] = (), gives: Collection[str] = ()
) -> Walkthrough:
    """The same walkthrough with every part it uses in it, those of its parts too, each file read once.

    `host` and `gives` are those of `read_walkthrough`. Raises `WalkthroughFault` with every fault of every file, each
    with its file and its line. What comes back is to be played and not to be written: its file still says ``file:``. A
    part that no step uses is not read, and one that has its steps already stays as it is."""
    return _Expansion(walkthrough, read, host, gives).whole()


@dataclass(frozen=True)
class _Scope:
    """One file, and the parts its steps may use by the names they go by there."""

    file: str
    steps: tuple[Step, ...]
    parts: Mapping[str, Part]
    data: Mapping[str, Words]


class _Expansion:
    def __init__(self, walkthrough: Walkthrough, read: ReadPart, host: Collection[str], gives: Collection[str]) -> None:
        self.walkthrough = walkthrough
        self.read = read
        self.host, self.gives = host, gives
        self.faults: set[Fault] = set()
        self.newer = False
        #: Every part's file by its name, read once; None for one with a fault.
        self.files: dict[str, _Scope | None] = {}
        self.letters = 0
        #: Every part under the name it goes by once all of them stand together. Its `file` is where its lines are.
        self.parts: dict[str, Part] = dict(walkthrough.parts)
        #: That name, by the part's file and its name there.
        self.names: dict[tuple[str, str], str] = {}
        self.taken = set(walkthrough.parts)
        #: The parts still to be put in: where each stands, what it goes by there, and the step that uses it first.
        self.asked: deque[tuple[_Scope, str, Step]] = deque()

    def whole(self) -> Walkthrough:
        found = self.walkthrough
        steps = self._named(_Scope("", found.steps, found.parts, found.data), found.steps)
        while self.asked:
            self._put_in(*self.asked.popleft())
        if not self.faults:
            self._sense(steps)
        if self.faults:
            faults = sorted(self.faults, key=lambda fault: (fault.file, fault.line, fault.message))
            raise WalkthroughFault(tuple(faults[:FAULTS_MAX]), newer=self.newer)
        return replace(found, steps=steps, parts=self.parts)

    def _fault(self, step: Step, message: str, file: str) -> None:
        self.faults.add(Fault(step.line, message, file))

    # -- putting them together -------------------------------------------------------------------------------------

    def _named(self, scope: _Scope, steps: tuple[Step, ...]) -> tuple[Step, ...]:
        """These steps of a file, with each part they use under the name it goes by among those of every file."""
        return tuple(
            replace(step, act=replace(step.act, words=self._name(scope, str(step.act.words), step)))
            if step.act is not None and step.act.verb == "use" and step.act.words in scope.parts
            else step
            for step in steps
        )

    def _name(self, scope: _Scope, name: str, step: Step) -> str:
        """What a part goes by: its own name in the walkthrough's file, and with its file's in any other."""
        if (scope.file, name) not in self.names:
            called = _free(f"{name} ({scope.file})", self.taken) if scope.file else name
            self.taken.add(called)
            self.names[scope.file, name] = called
            self.asked.append((scope, name, step))
        return self.names[scope.file, name]

    def _put_in(self, scope: _Scope, name: str, step: Step) -> None:
        part, called = scope.parts[name], self.names[scope.file, name]
        if part.steps or not part.file:
            self.parts[called] = Part(called, self._named(scope, part.steps), part.data, part.file or scope.file)
            return
        its = self._file(posixpath.normpath(posixpath.join(posixpath.dirname(scope.file), part.file)), scope, step)
        if its is not None:
            # What is said where the part is named goes before what its file says.
            self.parts[called] = Part(called, self._named(its, its.steps), {**its.data, **part.data}, its.file)

    def _file(self, file: str, scope: _Scope, step: Step) -> _Scope | None:
        """A part's file. `step` is the one that asks for it, where a file that cannot be read is said."""
        if file in self.files:
            return self.files[file]
        self.files[file] = None
        if len(self.files) > FILES_MAX:
            self._fault(step, f"Its parts stand in more than {FILES_MAX} files", scope.file)
            return None
        try:
            text = decoded(self.read(file))
            self.letters += len(text)
            if self.letters > LETTERS_MAX:
                self._fault(step, f"The files of its parts have more than {LETTERS_MAX:,} letters together", scope.file)
                return None
            # A name it does not fill itself is asked of whoever uses it, once every file is there.
            asks = {match[1] for match in PLACEHOLDER.finditer(text)}
            found = read_walkthrough(text, host=self.host, gives={*self.gives, *asks})
        except OSError as error:
            why = error.strerror or str(error)
            self._fault(step, f"The part's file {file} cannot be read: {why[:1].lower()}{why[1:]}", scope.file)
            return None
        except WalkthroughFault as fault:
            self.faults.update(replace(one, file=file) for one in fault.faults)
            self.newer = self.newer or fault.newer
            return None
        its = self.files[file] = _Scope(file, found.steps, found.parts, found.data)
        return its

    # -- what only all of them together show -------------------------------------------------------------------------

    def _sense(self, steps: tuple[Step, ...]) -> None:
        """That no part leads back to itself through the files, and that every name in one is filled by something."""
        uses = {name: [used for _, used in _uses(self.parts[name].steps)] for name in self.names.values()}
        try:
            # Those that are used come before those that use them.
            order = tuple(TopologicalSorter(uses).static_order())
        except CycleError as error:
            circle = set(error.args[1])
            for name in circle:
                for step, used in _uses(self.parts[name].steps):
                    if used in circle:
                        said = f"The part “{used}” leads back to itself, and would never end"
                        self._fault(step, said, self.parts[name].file)
            return
        asks: dict[str, set[str]] = {}
        for name in order:
            part = self.parts[name]
            asked = [self._asked(step, asks, part.file) for step in part.steps]
            asks[name] = set[str]().union(*asked) - set(part.data)
            if len(asks[name]) > ASKS_MAX:
                said = f"The part “{name}” leaves more than {ASKS_MAX} names to whoever uses it"
                self._fault(part.steps[0], said, part.file)
                return
        found = self.walkthrough
        by_row = {name for row in found.rows for name in row.data}
        filled = {*GIVEN, *self.gives, *found.data}
        for step in steps:
            # `read` has seen to the names in the walkthrough's own steps: what is left comes from a part's file.
            for name in sorted(self._asked(step, asks, "") - filled):
                if name not in by_row:
                    self._fault(
                        step, f"Nothing says what “{{{name}}}” is, which its part asks for. Say it under “data:”", ""
                    )
                for number, row in enumerate(found.rows, 1):
                    if name in by_row and name not in row.data:
                        said = f"The row “{row.name or number}” does not say what “{name}” is, which this part asks for"
                        self._fault(step, said, "")

    def _asked(self, step: Step, asks: Mapping[str, set[str]], file: str) -> set[str]:
        """The names a step is filled from, those of the part it uses that it does not say counted. What it says to a
        part of another file is judged on the way: whoever read this file could not."""
        names = set(words_in(step))
        for _, used in _uses((step,)):
            part = self.parts[used]
            takes = {*part.data, *asks[used], *(name for words in part.data.values() for name in places(words))}
            for given in step.data:
                if given not in takes:
                    self._fault(step, f"The part “{used}” takes no “{given}”", file)
            for name, usual in part.data.items():
                if usual is None and name not in step.data:
                    self._fault(step, f"Say what “{name}” is for the part “{used}”, under “data:”", file)
            names |= asks[used] - set(step.data)
        return names


def _uses(steps: Iterable[Step]) -> Iterator[tuple[Step, str]]:
    """The parts these steps use, each with its step."""
    for step in steps:
        if step.act is not None and step.act.verb == "use":
            yield step, str(step.act.words)


def _free(name: str, taken: Collection[str]) -> str:
    """This name, or with a number behind it when something else has it."""
    return next(one for number in count(1) if (one := name if number == 1 else f"{name} {number}") not in taken)


# -- Rows of data ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class FlowPlay:
    """One walkthrough to play once, with the set of data it is played with: ``player.run(one.walkthrough,
    row=one.row)``."""

    walkthrough: Walkthrough
    #: None for a walkthrough without rows. Here it always has a name, so its result says which it was.
    row: Row | None = None

    @property
    def name(self) -> str:
        return f"{self.walkthrough.name} · {self.row.name}" if self.row is not None else self.walkthrough.name


def walkthrough_plays(walkthrough: Walkthrough) -> tuple[FlowPlay, ...]:
    """How often a walkthrough is played: once, or once with each of its rows, in the order of the file. A row without a
    name goes by its place, ``Row 2``."""
    if not walkthrough.rows:
        return (FlowPlay(walkthrough),)
    taken = {row.name for row in walkthrough.rows}
    return tuple(
        FlowPlay(walkthrough, row if row.name else replace(row, name=_free(f"Row {number}", taken)))
        for number, row in enumerate(walkthrough.rows, 1)
    )


# -- Tags --------------------------------------------------------------------------------------------------------------


def tagged_walkthroughs(found: Mapping[K, Walkthrough], tags: Collection[str]) -> dict[K, Walkthrough]:
    """Those with any of these tags, in the order they are in; all of them when no tag is asked for. The keys are the
    caller's own, such as each one's file.

    Raises ValueError for a tag none of them has: a word mistyped would else play nothing, and nothing fails."""
    known = dict.fromkeys(tag for walkthrough in found.values() for tag in walkthrough.tags)
    unknown = [tag for tag in dict.fromkeys(tags) if tag not in known]
    if unknown:
        there = f"There is {one_of(known)}" if known else "None of them has a tag"
        raise ValueError(f"No walkthrough has the tag {one_of(f'“{tag}”' for tag in unknown)}. {there}")
    return {key: walkthrough for key, walkthrough in found.items() if not tags or set(tags) & set(walkthrough.tags)}
