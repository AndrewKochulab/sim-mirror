# SPDX-License-Identifier: Apache-2.0
"""What a recordings folder holds: the films recorded and the pictures taken, each beside a note of what it is.

A film is its files -- ``<id>.mp4``, ``<id>.gif``, a copy as ``<id>.pr.mp4`` -- with ``<id>.json`` saying what they are
and, where the screen could be pictured as it began, ``<id>.small.jpg`` to know it by in a list. A picture is a PNG
named the same way and nothing else: when it was taken, of which device and what it was called are read from its name,
and its id is that whole name, ``<...>.png``. So a film and a picture never have one id, also when both are of one
second.

**Only its own files.** What belongs to a film is what its note names, and what is named above. A file a person put
beside it, whatever its name, is never moved or removed.

**Deleting has a way back.** What is deleted is put away first, all of it or nothing, under hidden names nothing lists
or serves, and goes for good only after a while (`Recordings.delete`). What a process that ended left put away goes
once it is `STALE_S` old, when the folder is next looked at.

Every name asked for is checked against what a recording's file can be called, and a link that leads out of the folder
is not one of its files: nothing outside the folder is read, moved or deleted.
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
import os
import re
import secrets
import struct
import time
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

from sim_mirror.core.host_folders import in_a_hosts
from sim_mirror.protocol import Recording, RecordingFile
from sim_mirror.storage.private import write_atomic

logger = logging.getLogger(__name__)

_ID = r"[0-9]{8}-[0-9]{6}-[a-z0-9-]{1,64}"
#: A film's id: when it began, and the device's name made safe for a file.
FILM_ID = re.compile(rf"\A{_ID}\Z")
#: A picture's id: its file's name.
PICTURE_ID = re.compile(rf"\A{_ID}\.png\Z")
#: A kept file's name: the recording's id, and what it is.
FILE_NAME = re.compile(rf"\A{_ID}(?:\.[a-z]{{1,16}})?\.(mp4|gif|png|jpg)\Z")
#: What a film's file is called after its id.
_OF_A_FILM = re.compile(r"\A(?:\.[a-z]{1,16})?\.(mp4|gif)\Z")
#: What the name of a film's small picture ends in.
SMALL = ".small.jpg"
#: What the raw recording of a film that could not be rendered ends in: a simulator's movie, and a stream.
RAW = (".raw.mp4", ".raw")
#: What a film's note ends in. It is moved last, so a film half moved is still one.
NOTE = ".json"
#: What a file put away is called, hidden: its own name, then a mark that tells one delete from the next.
AWAY = ".gone"
_PUT_AWAY = re.compile(rf"\A\.(.+)\.([0-9a-f]{{8}}){re.escape(AWAY)}\Z")
#: How old a file put away is, in seconds, before whoever put it away is taken to have ended.
STALE_S = 60.0
_SLUG = re.compile(r"[^a-z0-9]+")
#: How a PNG begins: its mark, then its header's length and name, before its width and height.
_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


def slug_of(text: str) -> str:
    """A name made safe for a file: lower case letters, digits and dashes."""
    return _SLUG.sub("-", text.lower()).strip("-")


class Kept:
    """The films and pictures in one folder."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def _here(self, pattern: str) -> Iterator[Path]:
        return self.folder.glob(pattern) if self.folder.is_dir() else iter(())

    def films(self) -> list[Recording]:
        """The recordings kept, newest first."""
        found = [film for note in self._here(f"*{NOTE}") if (film := _film(note)) is not None]
        return sorted(found, key=lambda film: film["started_at"], reverse=True)

    def films_before(self, moment: float | None) -> list[Recording]:
        """The films that began before this moment, in seconds since 1970, newest first. For None, those an older
        SimMirror kept: its notes do not say what kind of recording they are of, as every one written since does."""
        if moment is None:
            return [film for film in self.films() if "kind" not in _said(self.folder / f"{film['id']}{NOTE}")]
        return [film for film in self.films() if _began(film) < moment]

    def pictures(self, devices: Iterable[str] = ()) -> list[Recording]:
        """The pictures kept, newest first. `devices` are the names of those there are, to know a picture's by."""
        known = {slug_of(name): name for name in devices}
        paths = [path for path in self._here("*.png") if PICTURE_ID.match(path.name) and self._inside(path)]
        found = [picture for path in paths if (picture := _picture(path, known)) is not None]
        return sorted(found, key=lambda picture: picture["started_at"], reverse=True)

    def all(self, devices: Iterable[str] = ()) -> list[Recording]:
        """Films and pictures together, newest first."""
        films = self.films()
        known = [*devices, *(film["device"] for film in films)]
        return sorted([*films, *self.pictures(known)], key=lambda one: one["started_at"], reverse=True)

    def film(self, identifier: str) -> Recording | None:
        return _film(self.folder / f"{identifier}{NOTE}") if FILM_ID.match(identifier) else None

    def file(self, name: str) -> Path | None:
        """A kept file by its name, or None: nothing outside the folder, and nothing but what a recording is."""
        path = self.folder / name
        return path if FILE_NAME.match(name) and self._inside(path) else None

    def file_before(self, name: str, moment: float | None) -> Path | None:
        """A file of one of `films_before` this moment, or None."""
        path = self.file(name)
        owned = (path in self._files(film["id"]) for film in self.films_before(moment)) if path is not None else ()
        return path if any(owned) else None

    def picture_before(self, path: Path, moment: float | None) -> bool:
        """Whether a path with every link followed is a file anywhere in the folder but in a host's, there before this
        moment and not written since. A picture has no note: nothing is known of it without a moment."""
        if moment is None or in_a_hosts(path):
            return False
        with contextlib.suppress(OSError):
            return path.is_relative_to(self.folder.resolve()) and path.is_file() and path.stat().st_mtime < moment
        return False

    def _inside(self, path: Path) -> bool:
        """Whether this is a file of the folder's: a link that leads out of it is not."""
        return path.is_file() and path.resolve().parent == self.folder.resolve()

    def holds(self, identifier: str) -> bool:
        """Whether there is a film or a picture of this id."""
        return bool(self._files(identifier))

    def _files(self, identifier: str) -> list[Path]:
        """Everything that is this film's or picture's own, its note last."""
        if PICTURE_ID.match(identifier):
            names = [identifier]
        elif (film := self.film(identifier)) is not None:
            made = [file["name"] for file in film["files"]]
            names = [*made, *(f"{identifier}{end}" for end in (SMALL, *RAW, NOTE))]
        else:
            return []
        return [path for name in names if (path := self.folder / name).is_file() or path.is_symlink()]

    def shown(self, identifier: str) -> Path | None:
        """The file to show of a film or a picture: its first, or the raw recording of one that has none."""
        beside = (SMALL, NOTE)
        there = (path for path in self._files(identifier) if path.is_file() and not path.name.endswith(beside))
        return next(there, None)

    def note(self, film: Recording) -> None:
        """Write what a film is whole, or not at all: a list never reads one half written."""
        write_atomic(self.folder / f"{film['id']}{NOTE}", json.dumps(film, indent=1).encode("utf-8"), mode=0o600)

    def put_away(self, identifier: str) -> str | None:
        """Put away everything of one film or picture. Answers this delete's mark, for `forget`, or None when there
        was nothing. Raises `OSError`, and leaves all of it, when a file cannot be moved."""
        files = self._files(identifier)
        if not files:
            return None
        mark = secrets.token_hex(4)
        _move([(path, path.with_name(f".{path.name}.{mark}{AWAY}")) for path in files])
        return mark

    def bring_back(self, identifier: str) -> bool:
        """Bring back what was put away. Answers whether it was still there. Raises `OSError`, and leaves all of it
        put away, when a file cannot be moved."""
        away = self._away(identifier)
        _move([(path, path.with_name(name)) for path, name, _ in away])
        return bool(away)

    def forget(self, identifier: str, mark: str) -> None:
        """Remove for good what one delete put away: not what was brought back and deleted again since."""
        for path, _, its in self._away(identifier):
            if its == mark:
                with contextlib.suppress(OSError):
                    path.unlink()

    def forget_stale(self) -> None:
        """Remove for good what a process that ended had put away."""
        for path in self._here(f".*{AWAY}"):
            with contextlib.suppress(OSError):
                # When its name changed, which leaves the time it was written as it was.
                if time.time() - path.lstat().st_ctime > STALE_S:
                    path.unlink()

    def _away(self, identifier: str) -> list[tuple[Path, str, str]]:
        """What is put away of a film or a picture, its note last: each with its own name, and its delete's mark."""
        if not (FILM_ID.match(identifier) or PICTURE_ID.match(identifier)):
            return []
        found = [(path, said[1], said[2]) for path in self._here(f".{identifier}.*") if (said := _named_away(path))]
        # A picture's file begins as a film's of the same second does, and is not the film's.
        own = [one for one in found if one[1] == identifier or not PICTURE_ID.match(one[1])]
        return sorted(own, key=lambda one: one[1].endswith(NOTE))

    def prune(self, keep: int) -> list[str]:
        """Let the oldest films go beyond `keep`; a picture stays until it is deleted. Answers the ids that went: one
        with a file that cannot be removed keeps its note, and goes the next time."""
        return [film["id"] for film in self.films()[keep:] if _remove(self._files(film["id"]))]


def _named_away(path: Path) -> re.Match[str] | None:
    return _PUT_AWAY.match(path.name)


def _move(moves: list[tuple[Path, Path]]) -> None:
    """Rename every file, or none: what was moved is moved back when one cannot be."""
    done: list[tuple[Path, Path]] = []
    try:
        for here, there in moves:
            here.rename(there)
            done.append((here, there))
    except OSError:
        for here, there in reversed(done):
            with contextlib.suppress(OSError):
                there.rename(here)
        raise


def _remove(files: list[Path]) -> bool:
    """Remove files in turn, up to one that cannot be. Answers whether all went."""
    try:
        for path in files:
            path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("%s could not be removed: %s", exc.filename, exc.strerror)
        return False
    return True


def _began(film: Recording) -> float:
    """When a film began, in seconds since 1970; never for a note that says no time."""
    with contextlib.suppress(ValueError):
        # Python 3.10 does not read the Z a note's time ends in.
        return datetime.fromisoformat(film["started_at"].replace("Z", "+00:00")).timestamp()
    return math.inf


def _film(note: Path) -> Recording | None:
    """What a note says was kept, or None when it is not one: a note is a film's only under the film's own name, so one
    copied by hand is not a second film. What it does not say of the film is said in its place."""
    film = _said(note)
    if not _is_film(film) or note.name != f"{film['id']}{NOTE}":
        return None
    small = note.with_name(f"{film['id']}{SMALL}")
    # A film kept by an older SimMirror says less of itself, and nothing of whether it stutters.
    capture = film.get("capture")
    told = {"kind": "film", "duration_ms": 0, "title": None, "by": None, "notes": [], **film}
    if not isinstance(film.get("device"), str):
        told["device"] = film["id"][16:].replace("-", " ")
    told["files"] = [_file_said(note.with_name(entry["name"]), entry) for entry in film["files"]]
    told["capture"] = {"stutters": False, **capture} if isinstance(capture, dict) else None
    told["small"] = small.name if small.is_file() else None
    return cast(Recording, told)


def _said(note: Path) -> Any:
    """What a note holds, or an empty one for one that cannot be read."""
    try:
        return json.loads(note.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _file_said(path: Path, entry: dict[str, Any]) -> dict[str, Any]:
    shape = {"format": path.suffix.removeprefix("."), "bytes": 0, "width": 0, "height": 0}
    # Where it is now: a film may have been moved here by hand, with its note.
    return {**shape, **entry, "name": path.name, "path": str(path)}


def _is_film(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("id"), str)
        and bool(FILM_ID.match(value["id"]))
        and isinstance(value.get("started_at"), str)
        and isinstance(value.get("files"), list)
        and all(isinstance(entry, dict) and _is_file_of(value["id"], entry.get("name")) for entry in value["files"])
    )


def _is_file_of(identifier: str, name: Any) -> bool:
    """Whether a file is this film's own by its name: the film's id, and what it is."""
    return isinstance(name, str) and name.startswith(identifier) and bool(_OF_A_FILM.match(name[len(identifier) :]))


def _picture(path: Path, devices: dict[str, str]) -> Recording | None:
    """A picture by its name, its size read from its first bytes; None when it is not one of these."""
    try:
        with path.open("rb") as opened:
            head = opened.read(len(_PNG) + 8)
        size = path.stat().st_size
        taken = datetime.strptime(path.stem[:15], "%Y%m%d-%H%M%S").astimezone(timezone.utc)
    except (OSError, ValueError):
        return None
    if not head.startswith(_PNG) or len(head) < len(_PNG) + 8:
        return None
    width, height = struct.unpack(">II", head[len(_PNG) :])
    device, title = _named(path.stem[16:], devices)
    file: RecordingFile = {
        "name": path.name,
        "path": str(path),
        "format": "png",
        "bytes": size,
        "width": width,
        "height": height,
    }
    return {
        "id": path.name,
        "kind": "picture",
        "device": device,
        "started_at": taken.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "duration_ms": 0,
        "files": [file],
        "notes": [],
        "capture": None,
        "title": title,
        "by": None,
        "small": path.name,
    }


def _named(rest: str, devices: dict[str, str]) -> tuple[str, str | None]:
    """The device a picture is of and what it was called, from what its name says after its time: the longest name of a
    device it begins with, then the label."""
    for slug in sorted(devices, key=len, reverse=True):
        if rest == slug or rest.startswith(f"{slug}-"):
            label = rest[len(slug) + 1 :].replace("-", " ").strip()
            return devices[slug], (label[:1].upper() + label[1:]) or None
    return rest.replace("-", " "), None


def private(path: Path) -> int:
    """Only its owner may read a file kept. Answers its size in bytes, 0 when it is not there."""
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)
        return path.stat().st_size
    return 0
