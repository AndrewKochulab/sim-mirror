# SPDX-License-Identifier: Apache-2.0
"""Reading what a walkthrough names beside itself -- a part, a picture, a message -- and nothing outside its folder.

A file may be somebody else's, and so may the folder it is in. A link is followed first and what it leads to is judged.
Then the way there is walked folder by folder with no link followed, each opened from the one before, so a folder that
becomes a link after it was judged leads nowhere. Where the system cannot open one thing from another, as on Windows,
only the last step is held so.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from pathlib import Path

#: Answers what is in a file, by its name from the walkthrough's folder: ``pictures/cat.jpg``. It raises OSError for one
#: that cannot be read, or may not be.
ReadBeside = Callable[[str], bytes]

#: Never through a link, and never waiting on what is no file, such as a pipe.
_FILE = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
_FOLDER = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_DIRECTORY", 0)


#: The largest picture or message a walkthrough may name.
NEEDED_MAX = 50_000_000


def needs_beside(walkthrough: Path, *, within: Path | None = None) -> ReadBeside:
    """Read what the walkthrough in this file `needs` -- pictures, a push message -- and nothing outside `within`: its
    own folder when nobody says. For `DeviceDriver(files=…)`."""
    return files_beside(walkthrough, most=NEEDED_MAX, within=within)


def files_beside(walkthrough: Path, *, most: int, within: Path | None = None, long: str = "") -> ReadBeside:
    """Read the files a walkthrough's file names, each of at most `most` bytes, and nothing outside `within`: its own
    folder when nobody says. `long` is what is said of a longer one."""
    folder = walkthrough.parent
    allowed = (within if within is not None else folder).resolve()

    def read(name: str) -> bytes:
        try:
            path = (folder / name).resolve()
        except (RuntimeError, ValueError) as error:  # links in a circle; a name no file can have
            raise OSError("no file can be there") from error
        if not path.is_relative_to(allowed):
            raise PermissionError("it is outside the folder walkthroughs are read from")
        with open(_opened(allowed, path.relative_to(allowed)), "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                raise OSError("it is not a file")
            found = file.read(most + 1)
        if len(found) > most:
            raise OSError(long or f"it is longer than {most:,} bytes")
        return found

    return read


def _opened(allowed: Path, inner: Path) -> int:
    """The file open for reading, each folder on the way opened from the one before and none through a link."""
    if os.open not in os.supports_dir_fd:
        return os.open(allowed / inner, _FILE)
    *folders, last = inner.parts or (".",)
    at = os.open(allowed, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        for folder in folders:
            inside = os.open(folder, _FOLDER, dir_fd=at)
            os.close(at)
            at = inside
        return os.open(last, _FILE, dir_fd=at)
    finally:
        os.close(at)
