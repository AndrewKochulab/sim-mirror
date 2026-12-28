# SPDX-License-Identifier: Apache-2.0
"""The surface a host application embeds SimMirror through.

A host builds one `Runtime` from its seams -- where settings come from, where state lives, which device a scope
remembers, what a scope may do, who is asking, and the words its messages use -- mounts the router factories under its
own prefixes, and gives its agents the relay's command line. Everything a host needs is named here; anything else in
the package may change between minor versions.

What that promise is worth is `docs/stability.md`: from 1.0 these names, their parameters and their fields do not break
in a minor release. `tests/unit/test_api.py` writes the list down so one cannot leave it by accident, and
`compat/surface-v3.json` holds each to what 3.0 made it, which kept all of 2.0 and 1.0.

Three of these are here because a real host needed them and had to reach past this surface to get them:
`InvalidScope`, which `Scope` raises; `JsonDeviceMemory`, so a host need not write a `DeviceMemory` of its own; and
`claims_dir`, which is how every host on one Mac sees the same device claims and so refuses each other's devices
rather than fighting over one.

`InputPause`, optional to pass to `Runtime.build`, is how a host tells agents to keep their gestures off a device while
its person uses it: SimMirror sees a person's input through a viewer, never a finger on a real phone's own screen.

A host that lets a page change its settings mounts `create_settings_router` with a `SettingsStore`, a
`SettingsAuthenticator` and, for the settings a page may not change alone, `Confirmations`. One that keeps its own
settings screens mounts none of it.

`FlowPlayer` plays a walkthrough -- a file `read_walkthrough` reads and `write_walkthrough` writes -- on a `FlowDriver`:
one a host writes for whatever it can look at and touch. `FlowThing`, `FlowLook`, `FlowDeed`, `FlowJudged` and
`FlowTrouble` are what the two say to each other, and `DeviceDriver` is SimMirror's own, for the devices of a `Runtime`,
with `needs_beside` to read the pictures and messages a file names;
`sim_mirror.testing.flows.FakeDriver` is one to test with. Between reading and playing, `expand_walkthrough` puts in the
parts that stand in files of their own, which `read_beside` opens, `walkthrough_plays` answers a `FlowPlay` for each row
of data, and `tagged_walkthroughs` chooses by tags.

A host can also run no SimMirror of its own and share the local daemon with other hosts instead: `DaemonHost`, with a
host token for its namespaces, answering `AgentAccess` for its agents and raising `DaemonRefused` or
`DaemonUnavailable`.

`analyse_motion` reads a run of pictures a host took itself as `sim_motion` reads its own: the same report and checks.
`compare_images` compares two pictures as `sim_compare` compares the screen with a reference: the same report, and the
side-by-side picture of where they differ.
"""

from __future__ import annotations

from sim_mirror.config.model import SimConfig
from sim_mirror.config.provenance import SettingOrigin
from sim_mirror.core.devices import JsonDeviceMemory
from sim_mirror.core.manager import SimulatorUnavailable
from sim_mirror.core.runtime import Runtime
from sim_mirror.flows.beside import needs_beside
from sim_mirror.flows.device_driver import DeviceDriver
from sim_mirror.flows.driver import FlowDeed, FlowJudged, FlowLook, FlowThing, FlowTrouble
from sim_mirror.flows.expand import (
    FlowPlay,
    expand_walkthrough,
    read_beside,
    tagged_walkthroughs,
    walkthrough_plays,
)
from sim_mirror.flows.model import Walkthrough, WalkthroughFault
from sim_mirror.flows.player import FlowEvent, FlowPlayer, FlowResult
from sim_mirror.flows.read import read_walkthrough
from sim_mirror.flows.write import write_walkthrough
from sim_mirror.host_copy import HostCopy
from sim_mirror.hosting import AgentAccess, DaemonHost, DaemonRefused
from sim_mirror.mcp.launcher import DaemonUnavailable
from sim_mirror.mcp.relay import relay_command
from sim_mirror.perception.compare import compare_images
from sim_mirror.perception.motion.whole import analyse_motion
from sim_mirror.scope import InvalidScope, Scope
from sim_mirror.seams import (
    Admission,
    Authenticator,
    Caller,
    ConfigSource,
    Confirmations,
    DeviceMemory,
    FlowDriver,
    FrameTimingSource,
    HeldDevice,
    InputPause,
    Person,
    Policy,
    Refused,
    SettingsAuthenticator,
    SettingsEditor,
    SettingsRefused,
    SettingsStore,
    StateStore,
    UsageProbe,
)
from sim_mirror.server.agent_routes import create_agent_router
from sim_mirror.server.http_routes import create_http_router
from sim_mirror.server.settings_routes import create_settings_router
from sim_mirror.server.socket_routes import create_socket_router
from sim_mirror.storage.app_support import claims_dir

__all__ = [
    "Admission",
    "AgentAccess",
    "Authenticator",
    "Caller",
    "ConfigSource",
    "Confirmations",
    "DaemonHost",
    "DaemonRefused",
    "DaemonUnavailable",
    "DeviceDriver",
    "DeviceMemory",
    "FlowDeed",
    "FlowDriver",
    "FlowEvent",
    "FlowJudged",
    "FlowLook",
    "FlowPlay",
    "FlowPlayer",
    "FlowResult",
    "FlowThing",
    "FlowTrouble",
    "FrameTimingSource",
    "HeldDevice",
    "HostCopy",
    "InputPause",
    "InvalidScope",
    "JsonDeviceMemory",
    "Person",
    "Policy",
    "Refused",
    "Runtime",
    "Scope",
    "SettingOrigin",
    "SettingsAuthenticator",
    "SettingsEditor",
    "SettingsRefused",
    "SettingsStore",
    "SimConfig",
    "SimulatorUnavailable",
    "StateStore",
    "UsageProbe",
    "Walkthrough",
    "WalkthroughFault",
    "analyse_motion",
    "claims_dir",
    "compare_images",
    "create_agent_router",
    "create_http_router",
    "create_settings_router",
    "create_socket_router",
    "expand_walkthrough",
    "needs_beside",
    "read_beside",
    "read_walkthrough",
    "relay_command",
    "tagged_walkthroughs",
    "walkthrough_plays",
    "write_walkthrough",
]
