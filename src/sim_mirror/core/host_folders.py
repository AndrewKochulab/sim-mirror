# SPDX-License-Identifier: Apache-2.0
"""Where a host that shares the daemon keeps its recordings, inside the person's recordings folder, and whether a path
is in one of these: nobody but that host's own agents may name a file there."""

from __future__ import annotations

import re
from itertools import pairwise
from pathlib import Path

#: The folder the hosts' folders are in.
HOSTS = "hosts"
#: The id in the folder of a host nobody can name.
NOBODY = "t00000000"
_NAMED = re.compile(r"\A(.+)-(t[0-9a-f]{8})\Z")


def host_folder(namespace: str, host_id: str) -> Path:
    """A host's folder, from the recordings folder: its namespace, to be known by, and its id, which no other has."""
    return Path(HOSTS) / f"{namespace}-{host_id}"


def host_named(folder: Path) -> tuple[str, str] | None:
    """The namespace and the id a host's folder is named for; None for a folder that is not a host's."""
    found = _NAMED.match(folder.name)
    return (found[1], found[2]) if found else None


def in_another_hosts(path: Path, own: Path) -> bool:
    """Whether a path with every link followed is in a host's folder that is not `own`. Compared without regard to
    case, as a Mac's disk names files."""
    parts, mine = _folded(path), _folded(own)
    return any(
        name == HOSTS and _NAMED.match(host) and parts[: at + 2] != mine
        for at, (name, host) in enumerate(pairwise(parts))
    )


def _folded(path: Path) -> tuple[str, ...]:
    return tuple(part.casefold() for part in path.parts)
