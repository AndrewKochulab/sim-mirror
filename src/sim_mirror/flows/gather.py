# SPDX-License-Identifier: Apache-2.0
"""What a file or a folder has to play: every walkthrough in it, whole and checked, or every fault of all of them.

All of it is read before anything is played. One file with a fault stops the whole of it: a run that plays the others
says less than somebody who reads "passed" takes it to say.

* **A folder** is read with the folders in it, those whose name begins with a dot and ``node_modules`` left out. A file
  that another one uses as a part is not played by itself, since a part is written to be given its data.
* **Nothing outside the folder** is read, and no link is followed (`flows.beside`).

Nothing here knows a device, so a file is checked wherever Python runs.
"""

from __future__ import annotations

import os
import posixpath
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path

from sim_mirror.flows.beside import files_beside
from sim_mirror.flows.expand import BYTES_MAX, expand_walkthrough, read_beside, tagged_walkthroughs
from sim_mirror.flows.model import Fault, Part, Secret, Step, Walkthrough, WalkthroughFault, Words
from sim_mirror.flows.read import read_walkthrough

#: How a walkthrough's file ends.
SUFFIXES = (".yaml", ".yml")
#: How many files one folder may have.
FILES_MAX = 1000
_LEFT_OUT = frozenset({"node_modules"})


@dataclass(frozen=True)
class Found:
    """One walkthrough's file."""

    #: Its name from the folder it was looked for in: ``sign-in/wrong-password.yaml``.
    name: str
    path: Path
    #: None when it has a fault.
    walkthrough: Walkthrough | None = None
    faults: tuple[Fault, ...] = ()


@dataclass(frozen=True)
class Gathered:
    """What was found, in the order of the names."""

    #: The folder the names are from.
    folder: Path
    files: tuple[Found, ...] = ()
    #: The files used as a part by another one, and so not played by themselves.
    parts: tuple[str, ...] = ()
    #: The files and folders that are links, and so left out.
    linked: tuple[str, ...] = ()
    #: Why nothing can be played though no file has a fault: no file there, a folder that cannot be read, a tag none
    #: of them has.
    why: str = ""

    @property
    def faulty(self) -> tuple[Found, ...]:
        return tuple(found for found in self.files if found.faults)


def _refuse(exc: OSError) -> None:
    raise exc


def walkthrough_files(folder: Path) -> Iterator[tuple[str, bool]]:
    """The names of the walkthroughs' files in a folder and those in it, in order, and whether each is a link. No link
    is followed, so a folder that is one is named itself. Raises OSError at a folder that cannot be read."""
    for at, folders, files in os.walk(folder, onerror=_refuse):
        folders[:] = sorted(name for name in folders if not name.startswith(".") and name not in _LEFT_OUT)
        of_files = [name for name in sorted(files) if name.lower().endswith(SUFFIXES) and not name.startswith(".")]
        for name in (*folders, *of_files):
            path = Path(at, name)
            linked = path.is_symlink()
            if linked or name in of_files:
                yield path.relative_to(folder).as_posix(), linked


def check(path: Path, name: str, *, within: Path) -> Found:
    """One file, read with the parts it uses."""
    try:
        raw = files_beside(path, most=BYTES_MAX, within=within)(path.name)
        walkthrough = expand_walkthrough(read_walkthrough(raw), read_beside(path, within=within))
    except WalkthroughFault as fault:
        return Found(name, path, None, fault.faults)
    except OSError as exc:
        return Found(name, path, None, (Fault(1, f"the file cannot be read: {exc.strerror or exc}"),))
    return Found(name, path, walkthrough)


def gather(path: Path, *, within: Path | None = None, tags: Collection[str] = ()) -> Gathered:
    """Every walkthrough of a file or a folder, those with one of the `tags` when there are any. `within` is the folder
    nothing outside of is read: the file's own, or the folder itself, when nobody says."""
    folder = path if path.is_dir() else path.parent
    allowed = within if within is not None else folder
    names: list[str] = []
    links: list[str] = []
    if path.is_dir():
        try:
            for name, is_link in walkthrough_files(path):
                (links if is_link else names).append(name)
                if len(names) + len(links) > FILES_MAX:
                    return Gathered(folder, why=f"{path} has more than {FILES_MAX:,} files: name a folder in it")
        except OSError as exc:
            # Nobody knows what is in there, so the rest passing would say too much.
            return Gathered(folder, why=f"{exc.filename or path} cannot be read: {exc.strerror or exc}")
        if not names:
            why = f"there is no walkthrough in {path}: their files end in {' or '.join(SUFFIXES)}"
            return Gathered(folder, linked=tuple(links), why=why)
    elif path.is_file():
        names = [path.name]
    else:
        return Gathered(folder, why=f"there is no file or folder {path}")
    found = [check(folder / name, name, within=allowed) for name in names]
    used = {part for one in found for part in _parts_of(one, folder)} if len(found) > 1 else set()
    whole = {one.name: one for one in found if one.name not in used}
    parts, linked = tuple(sorted(used & set(names))), tuple(links)
    if any(one.faults for one in whole.values()) or not tags:
        return Gathered(folder, tuple(whole.values()), parts, linked)
    try:
        kept = tagged_walkthroughs({name: one.walkthrough for name, one in whole.items() if one.walkthrough}, tags)
    except ValueError as exc:
        return Gathered(folder, parts=parts, linked=linked, why=str(exc))
    return Gathered(folder, tuple(whole[name] for name in kept), parts, linked)


def _parts_of(found: Found, folder: Path) -> Iterator[str]:
    """The files a walkthrough uses as parts, those of its parts too, by their names from the folder."""
    known = found.walkthrough
    if known is None:
        try:
            known = read_walkthrough(files_beside(found.path, most=BYTES_MAX, within=folder)(found.path.name))
        except (OSError, WalkthroughFault):
            return
    for part in known.parts.values():
        if part.file:
            yield posixpath.normpath(posixpath.join(posixpath.dirname(found.name), part.file))


def secrets_of(walkthrough: Walkthrough) -> set[str]:
    """The names of the secrets a walkthrough asks for, those of its parts and rows too."""
    names: set[str] = set()

    def words(values: Collection[Words | None]) -> None:
        names.update(value.name for value in values if isinstance(value, Secret))

    def steps(of: Collection[Step]) -> None:
        for step in of:
            words([*step.data.values(), step.act.words if step.act is not None else None])

    def part(one: Part) -> None:
        words([*one.data.values()])
        steps(one.steps)

    words([*walkthrough.data.values()])
    for row in walkthrough.rows:
        words([*row.data.values()])
    steps(walkthrough.steps)
    for one in walkthrough.parts.values():
        part(one)
    return names
