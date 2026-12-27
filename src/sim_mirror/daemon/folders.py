# SPDX-License-Identifier: Apache-2.0
"""A recordings folder for each host sharing the daemon: what one kept, another neither sees nor deletes.

The daemon's settings name one folder (`recording.folder`). The Mac's own scopes keep there what is recorded and
photographed. A scope in a host's namespace keeps it in ``hosts/<namespace>`` inside that folder, and everything that
asks for the folder -- the recordings, the pictures, what an agent may save to -- asks the settings, so it is said here
once. The settings panel reads the settings as they are written.
"""

from __future__ import annotations

import re
from dataclasses import replace

from sim_mirror.config.model import SimConfig
from sim_mirror.core.recordings import default_folder
from sim_mirror.daemon.tokens import TokenStore
from sim_mirror.scope import Scope
from sim_mirror.seams import ConfigSource

#: The folder the hosts' folders are in.
HOSTS = "hosts"
_CAPITAL = re.compile(r"[A-Z]")


def folder_of(namespace: str) -> str:
    """A namespace as a folder's name. A Mac's disk takes ``Notes`` and ``notes`` for one name, and they may be two
    hosts: a capital is written ``%n``, which no namespace can hold."""
    return _CAPITAL.sub(lambda capital: f"%{capital[0].lower()}", namespace)


class HostFolders:
    """A `ConfigSource` that gives each host's scopes the folder of their namespace."""

    def __init__(self, config: ConfigSource, tokens: TokenStore) -> None:
        self._config = config
        self._tokens = tokens

    def get(self, scope: Scope) -> SimConfig:
        config = self._config.get(scope)
        namespace, colon, _ = scope.id.partition(":")
        if not colon or self._tokens.host_of(scope.id) is None:
            return config
        return replace(config, recording_folder=str(default_folder(config) / HOSTS / folder_of(namespace)))
