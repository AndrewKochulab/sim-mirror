# SPDX-License-Identifier: Apache-2.0
"""A queue for heavy runs across the whole Mac: an exclusive flock(2) on a file other tools may lock too.

Several xcodebuild test runs at once -- from SimMirror's agents and from other tools on the same Mac -- overload it,
and each of them times out. ``test.lock_file`` names a file a `sim_test` run holds an exclusive lock on for as long as
its build tool runs, and ``build.lock_file`` one a `sim_build_run` build holds the same way, for its build and not its
install and launch. A run that finds the file locked waits its turn -- polling, so the event loop is never blocked and
a cancelled run stops waiting at once, the file closed and never locked. Another program joins the same queue by
locking the same file the same way:

    flock(2) with LOCK_EX on a descriptor of the file, opened with O_CREAT; held while its run goes, and released by
    unlocking or closing it, or by the process ending. Not lockf(3) or fcntl(2)'s POSIX record locks, which flock
    does not see. Two descriptors one process opened are two places in the queue.

The file is made, with its folder, when it is missing, and never deleted: another process may be waiting on it. Beside
it, ``<lock file>.holder`` says who holds it, so a run waiting can tell its agent:

    {"pid": 4242, "tool": "sim-mirror", "label": "<scope>/<lane>", "since": "2026-12-04T10:00:00Z"}

written whole by the holder just after it takes the lock, and removed by it just before it lets go. It is only a note,
and read as one: a note that is missing, cannot be read or is not that shape leaves the holder unknown, and one naming
a process that has ended is stale -- the lock went with that process, and whoever holds it now left no note.
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import json
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sim_mirror.platform.process import pid_alive
from sim_mirror.storage.private import write_atomic

#: What a holder's note is called: the lock file's name, and this.
HOLDER_SUFFIX = ".holder"
#: What SimMirror says it is in its note.
TOOL = "sim-mirror"
#: How often a run waiting its turn tries the lock again, in seconds.
POLL_S = 0.5
#: The most of a note that is read, and of each of its texts that is said.
NOTE_MAX = 4096
TEXT_MAX = 80


def holder_path(lock: Path) -> Path:
    """Where the note saying who holds a lock file is: beside it."""
    return lock.with_name(lock.name + HOLDER_SUFFIX)


def _utc(wall: float) -> str:
    return datetime.fromtimestamp(wall, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value: object) -> str:
    """A text of a note, as it may be said: one printable line, cut short."""
    if not isinstance(value, str):
        return ""
    said = "".join(ch for ch in " ".join(value.split()) if ch.isprintable())
    return said if len(said) <= TEXT_MAX else said[: TEXT_MAX - 1] + "…"


def _since(value: object) -> float | None:
    """When a note says its holder took the lock -- ISO 8601, in UTC unless it says otherwise -- on the wall clock."""
    if not isinstance(value, str):
        return None
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (when if when.tzinfo is not None else when.replace(tzinfo=timezone.utc)).timestamp()


def duration(seconds: float) -> str:
    """A span of time as a person reads it: ``45s``, ``2m10s``, ``1h05m``."""
    whole = max(0, round(seconds))
    if whole < 60:
        return f"{whole}s"
    if whole < 3600:
        return f"{whole // 60}m{whole % 60:02d}s"
    return f"{whole // 3600}h{whole % 3600 // 60:02d}m"


@dataclass(frozen=True)
class Holder:
    """Who a lock file's note says holds it."""

    pid: int | None
    tool: str
    label: str
    #: When it took the lock, on the wall clock; None when the note does not say.
    since: float | None
    #: Whether the process the note names has ended: the note outlived its holder.
    stale: bool

    def describe(self, now: float) -> str:
        """The holder as an agent is told: ``holder: sim-mirror pid 4242 · project/lane-a, 2m10s``."""
        said = "holder: " + (self.tool or "a process")
        said += f" pid {self.pid}" if self.pid is not None else ""
        said += f" · {self.label}" if self.label else ""
        said += f", {duration(now - self.since)}" if self.since is not None else ""
        if self.stale:
            said += " -- stale: that process has ended, and whoever holds the lock now left no note"
        return said


def read_holder(lock: Path, *, alive: Callable[[int], bool] = pid_alive) -> Holder | None:
    """Who the note beside a lock file says holds it -- None when there is no note, or it says nothing usable."""
    try:
        with holder_path(lock).open("rb") as note:
            data: Any = json.loads(note.read(NOTE_MAX))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    pid = data.get("pid")
    pid = pid if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 else None
    tool, label, since = _text(data.get("tool")), _text(data.get("label")), _since(data.get("since"))
    if pid is None and not tool and not label:
        return None
    return Holder(pid, tool, label, since, stale=pid is not None and not alive(pid))


def describe_holder(lock: Path, now: float, *, alive: Callable[[int], bool] = pid_alive) -> str:
    """Who holds a lock file, as its note says, for an agent whose run waits on it."""
    holder = read_holder(lock, alive=alive)
    return holder.describe(now) if holder is not None else "holder unknown: it left no note"


@dataclass(frozen=True)
class Queue:
    """A lock file runs wait their turn at: its path, the setting that named it, and how the note names the run."""

    path: Path
    #: ``test.lock_file`` or ``build.lock_file``.
    setting: str
    #: What the note beside the file says of the run holding it: its scope and lane, never a path.
    label: str
    poll_s: float = POLL_S

    def enter(self, *, pid: int | None = None, wall: Callable[[], float] = time.time) -> Turn:
        """A run's place in the queue: the file opened -- made, with its folder, when missing -- and locked at once
        when nobody holds it (`Turn.held`). Raises OSError when it cannot be opened or locked."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
        turn = Turn(self, descriptor, pid=os.getpid() if pid is None else pid, wall=wall)
        try:
            turn.take()
        except BaseException:
            turn.leave()
            raise
        return turn


class Turn:
    """A run's place at a lock file: the file open, and locked once it is the run's turn, until it leaves."""

    def __init__(self, queue: Queue, descriptor: int, *, pid: int, wall: Callable[[], float]) -> None:
        self.queue = queue
        self._descriptor = descriptor
        self._pid = pid
        self._wall = wall
        self._note: dict[str, Any] | None = None

    @property
    def held(self) -> bool:
        """Whether this run holds the lock now."""
        return self._note is not None

    def take(self) -> bool:
        """Lock the file when nobody else holds it, and write the note beside it: whether this run holds it now. Raises
        OSError when the file cannot be locked at all -- a file system without flock, say."""
        if self._note is not None:
            return True
        if self._descriptor < 0:
            return False
        try:
            fcntl.flock(self._descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        self._note = {"pid": self._pid, "tool": TOOL, "label": self.queue.label, "since": _utc(self._wall())}
        # Only a note: a run whose note cannot be written still holds its turn.
        with contextlib.suppress(OSError):
            write_atomic(holder_path(self.queue.path), json.dumps(self._note).encode(), mode=0o644)
        return True

    async def wait(self, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        """Wait until this run holds the lock. Cancelled, it stops waiting; `leave` closes the file."""
        while not self.take():
            await sleep(self.queue.poll_s)

    def leave(self) -> None:
        """Leave the queue: the note removed while it is still this run's, the lock let go and the file closed -- never
        deleted, since another process may wait on it. Leaving again does nothing."""
        if self._descriptor < 0:
            return
        if self._note is not None:
            note = holder_path(self.queue.path)
            with contextlib.suppress(OSError, ValueError):
                if json.loads(note.read_bytes()[:NOTE_MAX]) == self._note:
                    note.unlink()
            with contextlib.suppress(OSError):
                fcntl.flock(self._descriptor, fcntl.LOCK_UN)
        os.close(self._descriptor)
        self._descriptor, self._note = -1, None
