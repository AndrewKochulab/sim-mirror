# SPDX-License-Identifier: Apache-2.0
"""Lanes: several agents of one connection, each an agent of its own.

An agent connection -- one token, one `Caller.key` -- is one agent: its device, the folder it builds, its last look at
the screen, its pointer, the recordings it started and what ``device.exclusive`` holds against it are all keyed by it.
A client that runs several agents inside one session -- sub-agents working side by side -- shares one connection, so
they would share all of that and fight over one device.

A call may name a ``lane``: any short name of the caller's own, such as ``lane-a``. The call then acts as the agent
of that lane -- a `Caller` whose key is the connection's and the lane's together, and whose title says the lane, as
``Claude Code #3fa2 · lane-a`` -- so each lane has its own device binding, folder, snapshots, pointer and recordings,
and lanes of one connection are told about, and held off, each other's devices as two connections are. A call that
names none is the connection's own agent, exactly as before lanes. The connection ending lets go of every lane of it
(`of_connection`); each lane goes quiet on its own (``device.agent_idle_minutes``).
"""

from __future__ import annotations

import dataclasses
import re
from typing import Any

from sim_mirror.seams import Caller

#: The longest a lane's name may be.
LANE_MAX = 40
#: What a lane's name may hold: letters, digits, dots, dashes and underscores.
LANE_CHARACTERS = "A-Za-z0-9._-"
LANE_PATTERN = rf"^[{LANE_CHARACTERS}]{{1,{LANE_MAX}}}$"
_LANE = re.compile(rf"[{LANE_CHARACTERS}]{{1,{LANE_MAX}}}")
#: What joins a connection's key and a lane's name into the lane's key: never part of a lane's name.
SEPARATOR = "~"
#: What joins an agent's title and its lane's name, as viewers and other agents see it.
TITLE_JOINT = " · "
NOT_A_LANE = (
    f"lane is a name of your own for one of several agents sharing this connection: 1 to {LANE_MAX} letters, digits, "
    "dots, dashes or underscores, such as lane-a"
)


class InvalidLane(ValueError):
    """A call's ``lane`` that is not a lane's name."""


def lane_arg(value: object) -> str | None:
    """The lane a call's ``lane`` names, or None when it names none. Raises `InvalidLane`."""
    if value is None:
        return None
    if not isinstance(value, str) or not _LANE.fullmatch(value):
        raise InvalidLane(NOT_A_LANE)
    return value


def in_lane(caller: Caller, arguments: object) -> tuple[Caller, object]:
    """The agent a call acts as, and its arguments without ``lane``: the caller itself for a call that names no lane,
    else the caller's agent in that lane. Raises `InvalidLane`."""
    if not isinstance(arguments, dict) or "lane" not in arguments:
        return caller, arguments
    rest: dict[str, Any] = {name: value for name, value in arguments.items() if name != "lane"}
    lane = lane_arg(arguments["lane"])
    if lane is None:
        return caller, rest
    laned = dataclasses.replace(
        caller, key=f"{caller.key}{SEPARATOR}{lane}", title=f"{caller.title}{TITLE_JOINT}{lane}", lane=lane
    )
    return laned, rest


def of_connection(key: str, connection: str) -> bool:
    """Whether an agent keyed `key` is the connection keyed `connection` -- its own agent, or one of its lanes."""
    return key == connection or key.startswith(f"{connection}{SEPARATOR}")
