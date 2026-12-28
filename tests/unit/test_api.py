# SPDX-License-Identifier: Apache-2.0
"""The surface a host embeds SimMirror through, held to its promise.

`api.py` says everything a host needs is named there and anything else may change between minor versions. That is a
promise about a list, so the list is written down here: a name leaving it is a break a person has to decide on, and a
name arriving is a decision too -- adding one is adding something the project then has to keep.

The second test is the one that caught the omissions: it embeds SimMirror the way a host does, importing nothing but
this surface. A host that has to reach past `api` to do the ordinary thing has found a hole in it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from sim_mirror import api

#: Every name `api` offers. Change this list deliberately, with the change to `api.__all__`.
SURFACE = {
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
}


def test_the_public_surface_is_this_and_every_name_on_it_is_really_there() -> None:
    assert set(api.__all__) == SURFACE
    assert len(api.__all__) == len(SURFACE), "a name is listed twice"
    assert sorted(api.__all__) == list(api.__all__), "kept sorted, so a diff shows what changed"
    for name in SURFACE:
        assert getattr(api, name, None) is not None, name


def test_a_host_can_do_the_ordinary_things_without_reaching_past_it(tmp_path: Path) -> None:
    """Make a scope, be told when one cannot exist, remember a device, and find the claims every host shares."""
    scope = api.Scope(id="ws:alpha:checkout", group="alpha", label="alpha · checkout")
    assert scope.label == "alpha · checkout"
    with pytest.raises(api.InvalidScope):
        api.Scope(id="ws:alpha:check/out", group="alpha", label="odd")

    memory = api.JsonDeviceMemory(tmp_path / "devices.json")
    assert memory.assigned(scope, False) is None
    memory.choose(scope, False, "00000000-1111-2222-3333-444444444444")
    assert memory.assigned(scope, False) == "00000000-1111-2222-3333-444444444444"
    # Read back by a second memory over the same file: this is what surviving a restart means.
    assert api.JsonDeviceMemory(tmp_path / "devices.json").assigned(scope, False) == memory.assigned(scope, False)

    # The folder every host on the Mac shares, so two of them never drive one device.
    assert api.claims_dir({"SIM_MIRROR_CLAIMS_DIR": str(tmp_path / "claims")}) == tmp_path / "claims"


class Shell:
    """A host's own target, which is nothing SimMirror knows: a shell with one line of output and one key."""

    can = frozenset({"type", "keys", "env"})

    def __init__(self) -> None:
        self.typed, self.shown, self.closed = "", "ready", False

    async def open(self, walkthrough: api.Walkthrough, values: Mapping[str, str]) -> None:
        self.shown = f"ready for {walkthrough.name}"

    async def look(self, host: Mapping[str, Any]) -> api.FlowLook:
        return api.FlowLook((api.FlowThing("text", self.shown),))

    async def do(self, deed: api.FlowDeed) -> None:
        if deed.verb == "type":
            self.typed = deed.words
        elif self.typed == "exit":
            raise api.FlowTrouble("the shell ended", "gone")
        else:
            self.shown = self.typed

    async def check(self, rule: str, host: Mapping[str, Any]) -> api.FlowJudged:
        return api.FlowJudged(host["env"] == "HOME", "only HOME is set")

    async def settled(self) -> bool:
        return True

    async def relaunch(self) -> None: ...

    async def picture(self) -> bytes | None: ...

    async def log(self) -> Sequence[str]:
        return ()

    async def close(self) -> None:
        self.closed = True


async def test_a_host_plays_a_walkthrough_on_a_driver_of_its_own() -> None:
    text = """
name: Echo
steps:
  - see: ready for Echo
  - type: hello {n}
  - keys: Enter
    see: hello 7
  - env: HOME
"""
    walkthrough = api.read_walkthrough(text, host=["env"])
    assert api.read_walkthrough(api.write_walkthrough(walkthrough, host=["env"]), host=["env"]).steps
    shell = Shell()
    driver: api.FlowDriver = shell
    result: api.FlowResult = await api.FlowPlayer(driver, number=lambda: "7").run(walkthrough)
    assert (result.outcome, result.why, shell.closed) == ("passed", "", True)
    gone = api.read_walkthrough("name: Leave\nsteps:\n  - type: exit\n  - keys: Enter\n")
    events: list[api.FlowEvent] = [event async for event in api.FlowPlayer(driver).play(gone)]
    assert events[-1].result is not None and events[-1].result.outcome == "not_judged"
    with pytest.raises(api.WalkthroughFault, match="Line 2"):
        api.read_walkthrough("name: x\nsteps: [{ jump: high }]")
