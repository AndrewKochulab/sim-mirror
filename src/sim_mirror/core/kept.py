# SPDX-License-Identifier: Apache-2.0
"""What a recordings folder holds: the films recorded and the pictures taken, each beside a note of what it is.

A film is its files -- ``<id>.mp4``, ``<id>.gif``, a copy as ``<id>.pr.mp4`` -- with ``<id>.json`` saying what they are
and, where the screen could be pictured as it began, ``<id>.small.jpg`` to know it by in a list. A picture is a PNG
named the same way and nothing else: when it was taken, of which device and what it was called are read from its name.

**Deleting has a way back.** What is deleted is put away first, under hidden names nothing lists or serves, and goes for
good only after a while (`Recordings.delete`). What a process that ended left put away goes with the next one deleted or
kept, once it is `STALE_S` old.

Every name asked for is checked against what a recording's file can be called, so nothing outside the folder is read,
moved or deleted.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import struct
import time
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, cast

from sim_mirror.protocol import Recording, RecordingFile
from sim_mirror.storage.private import write_atomic

_ID = r"[0-9]{8}-[0-9]{6}-[a-z0-9-]{1,64}"
#: A recording's id: when it began, and the device's name made safe for a file.
IDENTIFIER = re.compile(rf"\A{_ID}\Z")
#: A kept file's name: the recording's id, and what it is.
FILE_NAME = re.compile(rf"\A{_ID}(?:\.[a-z]{{1,16}})?\.(mp4|gif|png|jpg)\Z")
#: What the name of a film's small picture ends in.
SMALL = ".small.jpg"
#: What a file put away is called beside its own name, hidden.
AWAY = ".gone"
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
        found = [film for note in self._here("*.json") if (film := _film(note)) is not None]
        return sorted(found, key=lambda film: film["started_at"], reverse=True)

    def pictures(self, devices: Iterable[str] = ()) -> list[Recording]:
        """The pictures kept, newest first. `devices` are the names of those there are, to know a picture's by."""
        known = {slug_of(name): name for name in devices}
        found = [picture for path in self._here("*.png") if (picture := _picture(path, known)) is not None]
        return sorted(found, key=lambda picture: picture["started_at"], reverse=True)

    def all(self, devices: Iterable[str] = ()) -> list[Recording]:
        """Films and pictures together, newest first."""
        films = self.films()
        known = [*devices, *(film["device"] for film in films)]
        return sorted([*films, *self.pictures(known)], key=lambda one: one["started_at"], reverse=True)

    def film(self, identifier: str) -> Recording | None:
        return _film(self.folder / f"{identifier}.json") if IDENTIFIER.match(identifier) else None

    def file(self, name: str) -> Path | None:
        """A kept file by its name, or None: nothing outside the folder, and nothing but what a recording is."""
        path = self.folder / name
        return path if FILE_NAME.match(name) and path.is_file() else None

    def holds(self, identifier: str) -> bool:
        """Whether there is a film or a picture of this id."""
        return bool(IDENTIFIER.match(identifier)) and any(True for _ in self._here(f"{identifier}.*"))

    def note(self, film: Recording) -> None:
        """Write what a film is whole, or not at all: a list never reads one half written."""
        write_atomic(self.folder / f"{film['id']}.json", json.dumps(film, indent=1).encode("utf-8"), mode=0o600)

    def put_away(self, identifier: str) -> bool:
        """Put away everything of one film or picture. Answers whether there was anything."""
        if not self.holds(identifier):
            return False
        for path in list(self._here(f"{identifier}.*")):
            with contextlib.suppress(OSError):
                path.rename(path.with_name(f".{path.name}{AWAY}"))
        return True

    def bring_back(self, identifier: str) -> bool:
        """Bring back what was put away. Answers whether it was still there."""
        away = self._away(identifier)
        for path in away:
            with contextlib.suppress(OSError):
                path.rename(path.with_name(path.name.removeprefix(".").removesuffix(AWAY)))
        return bool(away)

    def forget(self, identifier: str) -> None:
        """Remove for good what was put away."""
        for path in self._away(identifier):
            with contextlib.suppress(OSError):
                path.unlink()

    def forget_stale(self) -> None:
        """Remove for good what a process that ended had put away."""
        for path in self._here(f".*{AWAY}"):
            with contextlib.suppress(OSError):
                # When its name changed, which leaves the time it was written as it was.
                if time.time() - path.stat().st_ctime > STALE_S:
                    path.unlink()

    def _away(self, identifier: str) -> list[Path]:
        return list(self._here(f".{identifier}.*{AWAY}")) if IDENTIFIER.match(identifier) else []

    def prune(self, keep: int) -> list[str]:
        """Let the oldest films go beyond `keep`; a picture stays until it is deleted. Answers the ids that went."""
        gone = [film["id"] for film in self.films()[keep:]]
        for identifier in filter(IDENTIFIER.match, gone):
            for path in self._here(f"{identifier}.*"):
                with contextlib.suppress(OSError):
                    path.unlink()
        return gone


def _film(note: Path) -> Recording | None:
    """What a note says was kept, or None when it is not one."""
    with contextlib.suppress(OSError, ValueError):
        film = json.loads(note.read_text(encoding="utf-8"))
        if _is_film(film):
            small = note.with_name(f"{film['id']}{SMALL}")
            # A film kept by an older SimMirror says less of itself, and nothing of whether it stutters.
            capture = film.get("capture")
            said = {"kind": "film", "title": None, "by": None, **film}
            said["capture"] = {"stutters": False, **capture} if isinstance(capture, dict) else None
            said["small"] = small.name if small.is_file() else None
            return cast(Recording, said)
    return None


def _is_film(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("id"), str)
        and isinstance(value.get("started_at"), str)
        and isinstance(value.get("files"), list)
        and all(isinstance(entry, dict) and FILE_NAME.match(str(entry.get("name", ""))) for entry in value["files"])
    )


def _picture(path: Path, devices: dict[str, str]) -> Recording | None:
    """A picture by its name, its size read from its first bytes; None when it is not one of these."""
    if not IDENTIFIER.match(path.stem):
        return None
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
        "id": path.stem,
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
