# SPDX-License-Identifier: Apache-2.0
"""A recordings folder for each host sharing the daemon: what one kept, another neither sees nor deletes.

The daemon's settings name one folder (`recording.folder`). The Mac's own scopes keep there what is recorded and
photographed. A host's scopes keep it in ``hosts/<namespace>-<the host's id>`` inside that folder (`core.host_folders`),
and everything that asks for the folder -- the recordings, the pictures, what an agent may save to -- asks the settings,
so it is said here once. The settings panel reads the settings as they are written. The id is the host's token's, so a
host made later is given nothing of an earlier one of the same namespace.

Two things are shown beside a folder's own (`HostFolders.beside`):

* to a host that shared the daemon before each had a folder: the films of that time, which are in the folder itself and
  do not say whose they are. It lists and plays them, as it did, and its agents still compare with a picture of that
  time; only the Mac's own pages delete one. A person may show them to another host too (`TokenStore.show_shared`).
* to the Mac's own scopes: what a host kept that has been revoked since. Nobody else is left to see it.
"""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from sim_mirror.config.model import SimConfig
from sim_mirror.core.host_folders import HOSTS, NOBODY, host_folder, host_named
from sim_mirror.core.recordings import Beside, default_folder
from sim_mirror.daemon.tokens import TokenRecord, TokenStore
from sim_mirror.scope import Scope
from sim_mirror.seams import ConfigSource
from sim_mirror.storage.private import ensure_private_dir


class HostFolders:
    """A `ConfigSource` that gives each host's scopes that host's folder."""

    def __init__(self, config: ConfigSource, tokens: TokenStore) -> None:
        self._config = config
        self._tokens = tokens

    def get(self, scope: Scope) -> SimConfig:
        config = self._config.get(scope)
        within = self._within(scope.id) if ":" in scope.id else None
        return config if within is None else replace(config, recording_folder=str(default_folder(config) / within))

    def _within(self, scope_id: str) -> Path | None:
        """Where a scope's host keeps its films, inside the Mac's folder; None for one of the Mac's own scopes. While
        nobody can tell whose a scope is, it is not given the Mac's films."""
        hosts = self._tokens.hosts()
        if hosts is None:
            return host_folder(scope_id.partition(":")[0], NOBODY)
        return next((_folder_of(host) for host in hosts if host.covers(scope_id)), None)

    def beside(self, folder: Path) -> Sequence[Beside]:
        """What is shown with what this folder holds."""
        known = self._tokens.hosts()
        if known is None:
            return ()
        hosts = {_folder_of(host): host for host in known}
        mine = next((host for within, host in hosts.items() if folder.parts[-2:] == within.parts), None)
        if mine is not None:
            since = self._tokens.apart_since
            if mine.shared == "given":
                return (Beside(folder.parent.parent, looked_at=True),)
            return (Beside(folder.parent.parent, True, since),) if mine.shared == "then" and since is not None else ()
        return tuple(Beside(one) for one in kept_by(folder) if one.relative_to(folder) not in hosts)


def _folder_of(host: TokenRecord) -> Path:
    return host_folder(host.namespaces[0], host.id)


def hand_over(folder: Path, earlier: str, host: TokenRecord) -> int:
    """Give a host what an earlier one kept, by the earlier one's id: how many files and folders went. What the host has
    under the same name stays its own, and the other stays where it was."""
    left = next((one for one in kept_by(folder) if (named := host_named(one)) and named[1] == earlier), None)
    if left is None:
        return 0
    mine = ensure_private_dir(folder / _folder_of(host))
    moved = [one.rename(mine / one.name) for one in sorted(left.iterdir()) if not (mine / one.name).exists()]
    with contextlib.suppress(OSError):
        left.rmdir()
    return len(moved)


def kept_by(folder: Path) -> list[Path]:
    """The folders hosts have in this recordings folder, those of hosts that are no more among them."""
    return sorted(one for one in (folder / HOSTS).glob("*") if one.is_dir() and not one.is_symlink())
