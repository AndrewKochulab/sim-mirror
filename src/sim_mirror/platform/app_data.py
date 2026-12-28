# SPDX-License-Identifier: Apache-2.0
"""What an app wrote on a simulator, set aside so that the app is as just installed, and put back.

Nothing of it is copied and nothing of it is deleted. Each thing in the app's folder is moved to a **shelf** on the same
disk, outside every app's folders and inside the simulator's own, so it goes when the simulator goes. What is deleted
when it comes back is only what was written there meanwhile -- and not even that when it comes back late, after a
program was killed: somebody may have used the app since, so what they wrote is moved to the shelf.

It can be ended at any step and goes on from there. ``away`` on the shelf says that all of the app's own things are set
aside, so that whatever is in its folder came later. Without it, what is in the folder is the app's own still, or again,
and only what is on the shelf is moved back.

    <the simulator's data>/sim-mirror/<app>/<folder>/aside/…      what the app had
                                                    /away         all of it is there
                                                    /states/<name>/…   a state that was kept
                                                    /found/<when>/…    what was there when it came back late

Links are moved and deleted as links; none is followed. Files only: that no app writes there meanwhile, and that the
device reads its settings again, is up to whoever calls.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import time
from pathlib import Path

logger = logging.getLogger(__name__)

#: The folder of the shelves, in a simulator's data.
SHELVES = "sim-mirror"
#: What says whose an app's folder is. It stays where it is.
OWNERS = re.compile(r"\A\.com\.apple\.[\w.-]+\.plist\Z")
#: What every app finds in its folder when it is first opened.
FRESH = ("Documents", "Library/Caches", "Library/Preferences", "SystemData", "tmp")
#: What an app or a group may be named: never a way out of a folder.
_NAME = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,254}\Z")


class Shelf:
    """The shelf of one of an app's folders."""

    def __init__(self, data_dir: Path, app: str, folder: str, home: Path, *, fresh: tuple[str, ...] = ()) -> None:
        if not _NAME.match(app) or not _NAME.match(folder):
            raise ValueError(f"not an app's folder: {app!r} {folder!r}")
        # What is in it will be deleted: never anywhere but among the simulator's own apps.
        if data_dir.resolve() / "Containers" not in home.resolve().parents:
            raise ValueError(f"{home} is not a folder of an app of this simulator")
        #: The app's folder itself, and what is in it when it is new.
        self.home = home
        self.fresh = fresh
        self.shelf = data_dir / SHELVES / app / folder
        self.aside, self.away, self.states = self.shelf / "aside", self.shelf / "away", self.shelf / "states"

    def set_aside(self, state: str = "") -> None:
        """Leave the folder as it is in a new app, or with the state kept under this name."""
        if self.aside.exists():
            raise FileExistsError("what the app had is set aside already")
        self.aside.mkdir(parents=True)
        for one in _all(self.home):
            os.rename(one, self.aside / one.name)
        self.away.touch()
        if state and (self.states / state).is_dir():
            _copy(self.states / state, self.home)
        for name in self.fresh:
            (self.home / name).mkdir(parents=True, exist_ok=True)

    def put_back(self, *, late: bool = False) -> None:
        """What the app had, and nothing that came later. Without anything set aside it does nothing. `late` keeps what
        came later on the shelf, since it need not be the walkthrough's."""
        if not self.aside.is_dir():
            return
        found = self.shelf / "found" / str(time.time_ns())

        def drop(one: Path) -> None:
            if not late:
                _remove(one)
            elif one.exists() or one.is_symlink():
                found.mkdir(parents=True, exist_ok=True)
                os.rename(one, found / one.name)

        if self.away.exists():
            for one in _all(self.home):
                drop(one)
            self.away.unlink()
        for one in list(self.aside.iterdir()):
            # Made anew in its place before all was aside, or while it came back.
            drop(self.home / one.name)
            os.rename(one, self.home / one.name)
        self.aside.rmdir()
        if found.exists():
            logger.warning("what was written there since is kept in %s", found)

    def keep(self, state: str) -> None:
        """Keep the folder as it is now under a name. One of that name is replaced once the new one is whole."""
        new, old = self.states / f".{state}.new", self.states / f".{state}.old"
        _remove(new)
        new.mkdir(parents=True)
        _copy(self.home, new)
        _remove(old)
        if (self.states / state).exists():
            os.rename(self.states / state, old)
        os.rename(new, self.states / state)
        _remove(old)

    def kept(self) -> list[str]:
        """The names of the states that were kept."""
        if not self.states.is_dir():
            return []
        return sorted(one.name for one in self.states.iterdir() if not one.name.startswith("."))


def _all(home: Path) -> list[Path]:
    return [one for one in home.iterdir() if not OWNERS.match(one.name)]


def _copy(home: Path, to: Path) -> None:
    for one in _all(home):
        if one.is_dir() and not one.is_symlink():
            shutil.copytree(one, to / one.name, symlinks=True, dirs_exist_ok=True)
        else:
            shutil.copy2(one, to / one.name, follow_symlinks=False)


def _remove(one: Path) -> None:
    if one.is_dir() and not one.is_symlink():
        shutil.rmtree(one)
    else:
        one.unlink(missing_ok=True)
