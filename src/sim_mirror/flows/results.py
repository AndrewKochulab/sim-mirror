# SPDX-License-Identifier: Apache-2.0
"""A results folder: what came of a run, for a program and for a person.

    result.json                          everything that is known, written again after each play
    junit.xml                            the same for a build server, as JUnit's XML
    films/001-add-a-note.mp4             each play from its start to its end
    pictures/001-add-a-note-try-1.jpg    what the screen showed when a try did not pass
    logs/001-add-a-note-try-1.log        what the app wrote in a try that did not pass

**What is not judged never reads as passed.** In JUnit's words it is an ``error``, as a file with a fault is, and a
build server counts both as broken. One that passed only when it was tried again passed, and says that it is flaky.

A secret is in none of it: the player took it out of every word before it came here (`flows.player`). A picture and a
film show what the screen showed.

Nothing here knows a device. Files are written whole or not at all, for their owner alone, and nothing that was in the
folder is deleted.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import unicodedata
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any, Literal

from sim_mirror.flows.gather import Found
from sim_mirror.flows.player import FlowResult, FlowStep, FlowTry
from sim_mirror.storage.private import write_atomic

#: The version of `RESULT`. It grows by new fields only; a reader passes over those it does not know.
VERSION = 1
RESULT, JUNIT = "result.json", "junit.xml"
#: What a run ends with, as a command does.
PASSED, FAILED, FAULTY, NO_DEVICE, NOT_JUDGED = 0, 1, 2, 3, 4
State = Literal["running", "ended", "stopped"]
_SLUG_MAX = 60
#: What XML cannot hold, however it is written: most control characters, halves of a pair, and two that are no letters.
_NOT_XML = dict.fromkeys(
    [*({*range(0x20)} - {0x9, 0xA, 0xD}), *range(0xD800, 0xE000), 0xFFFE, 0xFFFF], "\N{REPLACEMENT CHARACTER}"
)


@dataclass(frozen=True)
class Played:
    """One walkthrough played once, with one set of its data."""

    #: Its place in the run, from 1.
    number: int
    #: The file's name from the folder the run was asked for.
    file: str
    name: str
    result: FlowResult
    id: str = ""
    tags: tuple[str, ...] = ()
    took_ms: int = 0
    #: How many things it saw as they must be, over the steps that passed.
    checked: int = 0
    #: What a reader should know, such as why there is no film.
    notes: tuple[str, ...] = ()
    #: Where its film is, from the results folder; empty for none.
    film: str = ""


@dataclass(frozen=True)
class Ran:
    """A whole run, as far as it is."""

    #: What was asked for: a file or a folder.
    asked: str
    started_at: str
    state: State = "running"
    seed: int = 0
    device: Mapping[str, Any] = field(default_factory=dict)
    #: How many plays there are in all.
    total: int = 0
    played: tuple[Played, ...] = ()
    #: The files with a fault. With one of them nothing is played.
    faulty: tuple[Found, ...] = ()
    #: Files used as a part by another one, which were not played by themselves.
    parts: tuple[str, ...] = ()
    #: Files and folders that are links, which were left out.
    linked: tuple[str, ...] = ()
    #: Why nothing was played, where that is no file's fault.
    why: str = ""
    took_ms: int = 0

    @property
    def exit_code(self) -> int:
        """0 all passed; 1 one failed; 2 a file has a fault; 3 no device to play on; 4 something was not judged, which a
        run of nothing is too."""
        if self.faulty:
            return FAULTY
        codes = {one.result.exit_code for one in self.played}
        if len(self.played) < self.total or not self.played:
            codes.add(NOT_JUDGED)
        return next((code for code in (FAILED, NO_DEVICE, NOT_JUDGED) if code in codes), PASSED)

    @property
    def counts(self) -> dict[str, int]:
        outcomes = [one.result.outcome for one in self.played]
        return {
            "passed": outcomes.count("passed"),
            "failed": outcomes.count("failed"),
            "flaky": outcomes.count("flaky"),
            "not_judged": outcomes.count("not_judged") + max(0, self.total - len(self.played)),
        }


def slug(name: str) -> str:
    """A name as part of a file's name: small letters, digits and dashes."""
    letters = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", letters)[:_SLUG_MAX].strip("-") or "walkthrough"


def stem(played: Played) -> str:
    return f"{played.number:03d}-{slug(played.name)}"


# -- as a program reads it ---------------------------------------------------------------------------------------------


def _step(step: FlowStep) -> dict[str, Any]:
    return {
        "number": step.number,
        "line": step.line,
        "said": step.said,
        "state": step.state,
        "why": step.why,
        "cause": step.cause,
        "at_ms": step.at_ms,
        "took_ms": step.took_ms,
        "box": list(step.box) if step.box is not None else None,
    }


def _picture(played: Played, attempt: int, one: FlowTry) -> str | None:
    return f"pictures/{stem(played)}-try-{attempt}.jpg" if one.picture is not None else None


def _log(played: Played, attempt: int, one: FlowTry) -> str | None:
    return f"logs/{stem(played)}-try-{attempt}.log" if one.log and one.state != "passed" else None


def _played(played: Played) -> dict[str, Any]:
    result = played.result
    return {
        "number": played.number,
        "file": played.file,
        "id": played.id,
        "name": played.name,
        "row": result.row,
        "tags": list(played.tags),
        "outcome": result.outcome,
        "cause": result.cause,
        "why": result.why,
        "took_ms": played.took_ms,
        "checked": played.checked,
        "film": played.film or None,
        "notes": list(played.notes),
        "tries": [
            {
                "state": one.state,
                "cause": one.cause,
                "why": one.why,
                "took_ms": one.took_ms,
                "picture": _picture(played, attempt, one),
                "log": _log(played, attempt, one),
                "steps": [_step(step) for step in one.steps],
            }
            for attempt, one in enumerate(result.tries, 1)
        ],
    }


def fields(ran: Ran) -> dict[str, Any]:
    """The whole of it, as `RESULT` has it."""
    return {
        "version": VERSION,
        "state": ran.state,
        "exit_code": None if ran.state == "running" else ran.exit_code,
        "asked": ran.asked,
        "started_at": ran.started_at,
        "took_ms": ran.took_ms,
        "seed": ran.seed,
        "device": dict(ran.device) or None,
        "total": ran.total,
        "counts": ran.counts,
        "why": ran.why,
        "faulty": [
            {
                "file": found.name,
                "faults": [{"file": f.file or found.name, "line": f.line, "message": f.message} for f in found.faults],
            }
            for found in ran.faulty
        ],
        "parts": list(ran.parts),
        "linked": list(ran.linked),
        "played": [_played(one) for one in ran.played],
    }


# -- as a build server reads it ----------------------------------------------------------------------------------------


def _xml(text: str) -> str:
    return text.translate(_NOT_XML)


def _class(file: str) -> str:
    """A file as the name of a test's class: ``sign-in/wrong-password.yaml`` is ``sign-in.wrong-password``."""
    return _xml(re.sub(r"\.ya?ml\Z", "", file, flags=re.I).replace("/", "."))


def _seconds(ms: int) -> str:
    return f"{ms / 1000:.3f}"


def step_line(step: FlowStep) -> str:
    """One step on one line: what it does and how long it took -- or why it was passed over, or went wrong."""
    begins = f"{step.number:>3}  {step.said}"
    if step.state == "passed":
        return f"{begins:<30} {step.took_ms / 1000:.1f} s"
    return f"{begins}: {'passed over, ' if step.state == 'skipped' else ''}{step.why}"


def junit(ran: Ran) -> bytes:
    """`JUNIT`: one suite, a case for each play and each file with a fault."""
    suites = ElementTree.Element("testsuites")
    suite = ElementTree.SubElement(suites, "testsuite", name=_xml(ran.asked), timestamp=ran.started_at)
    failures = errors = 0
    for found in ran.faulty:
        case = ElementTree.SubElement(suite, "testcase", classname=_class(found.name), name="it can be read", time="0")
        said = "\n".join(map(str, found.faults))
        error = ElementTree.SubElement(case, "error", type="fault", message=_xml(said.splitlines()[0]))
        error.text = _xml(said)
        errors += 1
    for one in ran.played:
        result = one.result
        case = ElementTree.SubElement(
            suite, "testcase", classname=_class(one.file), name=_xml(one.name), time=_seconds(one.took_ms)
        )
        if result.outcome in ("failed", "not_judged"):
            kind = "failure" if result.outcome == "failed" else "error"
            failures, errors = failures + (kind == "failure"), errors + (kind == "error")
            wrong = ElementTree.SubElement(case, kind, type=result.cause or kind, message=_xml(result.why))
            wrong.text = _xml("\n".join([result.why, "", *map(step_line, result.steps)]))
        if result.outcome == "flaky":
            out = ElementTree.SubElement(case, "system-out")
            out.text = _xml(f"flaky: it passed at try {len(result.tries)}. At first: {result.why}")
    if len(ran.played) < ran.total:
        # Said while it goes on too: a run that was killed leaves the file it had.
        missing = ran.total - len(ran.played)
        case = ElementTree.SubElement(suite, "testcase", classname="sim-mirror", name="all were played", time="0")
        said = f"{missing} of {ran.total} were not played: {ran.why or 'the run has not ended'}"
        ElementTree.SubElement(case, "error", type="not_played", message=_xml(said)).text = _xml(said)
        errors += 1
    elif ran.why and not ran.played and not ran.faulty:
        case = ElementTree.SubElement(
            suite, "testcase", classname="sim-mirror", name="there is something to play", time="0"
        )
        ElementTree.SubElement(case, "error", type="nothing", message=_xml(ran.why)).text = _xml(ran.why)
        errors += 1
    for element in (suites, suite):
        element.set("tests", str(len(suite)))
        element.set("failures", str(failures))
        element.set("errors", str(errors))
        element.set("time", _seconds(ran.took_ms))
    ElementTree.indent(suites)
    written: bytes = ElementTree.tostring(suites, encoding="utf-8")
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + written + b"\n"


# -- the folder --------------------------------------------------------------------------------------------------------


class ResultsFolder:
    """Writes what came of a run into a folder, as it comes. Raises OSError where it cannot be written."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _file(self, name: str) -> Path:
        path = self.folder / name
        if path.parent != self.folder:
            path.parent.mkdir(exist_ok=True, mode=0o700)
            if path.parent.is_symlink():
                # What stands behind it is somebody's, and none of this run's.
                raise OSError(f"{path.parent.name} is a link")
        return path

    def _copy(self, film: Path, name: str) -> None:
        """The film whole, or not at all. A link of its name is replaced and never written through."""
        path = self._file(name)
        descriptor, beside = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        os.close(descriptor)
        try:
            shutil.copyfile(film, beside)
            os.replace(beside, path)
        except BaseException:
            with suppress(OSError):
                os.unlink(beside)
            raise

    def keep(self, played: Played, film: Path | None = None) -> Played:
        """Write the pictures, the logs and the film of one play. Answers it with where its film is, without what is on
        the disk now, and with a note for each that could not be written."""
        notes = list(played.notes)

        def kept(what: str, write: Callable[[], None]) -> bool:
            try:
                write()
            except OSError as exc:
                notes.append(f"{what} could not be saved: {exc.strerror or exc}")
                return False
            return True

        def put(name: str, data: bytes) -> None:
            write_atomic(self._file(name), data, mode=0o600)

        tries = []
        for attempt, one in enumerate(played.result.tries, 1):
            picture, log = _picture(played, attempt, one), _log(played, attempt, one)
            pictured = picture is not None and kept("its picture", partial(put, picture, one.picture or b""))
            text = ("\n".join(one.log) + "\n").encode("utf-8", "replace")
            logged = log is not None and kept("its log", partial(put, log, text))
            tries.append(replace(one, picture=b"" if pictured else None, log=("",) if logged else ()))
        name = f"films/{stem(played)}{film.suffix}" if film is not None else ""
        if film is not None and not kept("its film", partial(self._copy, film, name)):
            name, notes[-1] = "", f"{notes[-1]}. It stays with the recordings"
        return replace(played, film=name, notes=tuple(notes), result=replace(played.result, tries=tuple(tries)))

    def write(self, ran: Ran) -> None:
        data = json.dumps(fields(ran), ensure_ascii=False, indent=1) + "\n"
        write_atomic(self._file(RESULT), data.encode("utf-8", "replace"), mode=0o600)
        write_atomic(self._file(JUNIT), junit(ran), mode=0o600)


# -- as a person reads it ----------------------------------------------------------------------------------------------


def _many(count: int, one: str, more: str = "") -> str:
    return f"{count:,} {one if count == 1 else more or f'{one}s'}"


def play_line(played: Played) -> str:
    """What came of one play, in a sentence."""
    result, steps = played.result, [step for step in played.result.steps if step.state == "passed"]
    did = f"{_many(len(steps), 'step')}, {_many(played.checked, 'thing')} checked"
    if result.outcome == "passed":
        return f"Passed. {did}"
    if result.outcome == "flaky":
        return f"Passed at try {len(result.tries)}, so it is flaky. At first: {result.why}"
    which = ". Nothing was done to any of them: say which one, with its kind, near, in or nth"
    more = which if result.cause == "several" else ""
    return f"{'Failed' if result.outcome == 'failed' else 'Not judged'}: {result.why}{more}"


def link_line(name: str) -> str:
    return f"{name} is a link, and is left out"


def summary(ran: Ran) -> list[str]:
    """What came of the whole run, in a few lines. The last one says it."""
    left_out = [link_line(name) for name in ran.linked]
    if ran.faulty:
        faults: Iterable[str] = (
            f"{fault.file or found.name}, line {fault.line}: {fault.message}"
            for found in ran.faulty
            for fault in found.faults
        )
        return [*left_out, *faults, f"Nothing was played: {_many(len(ran.faulty), 'file has', 'files have')} a fault"]
    if not ran.total:
        return [*left_out, f"Nothing was played: {ran.why}"]
    counts = ran.counts
    names: Sequence[tuple[str, str]] = (
        ("passed", "passed"),
        ("flaky", "flaky"),
        ("failed", "failed"),
        ("not_judged", "not judged"),
    )
    said = ", ".join(f"{counts[key]} {word}" for key, word in names if counts[key])
    return [*left_out, f"{_many(ran.total, 'walkthrough')}: {said}", *([ran.why] if ran.why else [])]
