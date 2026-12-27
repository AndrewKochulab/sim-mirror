# SPDX-License-Identifier: Apache-2.0
"""The seams between SimMirror and whatever runs it: the few things a host decides.

SimMirror's core boots devices, streams them and plays gestures. What it must *ask* is here, as protocols a host
implements -- the standalone daemon's implementations are in `sim_mirror.daemon`, and a host embedding SimMirror
passes its own to `sim_mirror.api.Runtime.build`:

* `ConfigSource` -- a scope's settings, read on every operation so a change applies at once;
* `StateStore` -- where builds are kept, where sockets, logs and claims live, and who owns them;
* `DeviceMemory` -- which simulator a scope uses, remembered between runs. `JsonDeviceMemory` is the one
  SimMirror ships, over a file; a host with somewhere better to put it -- a database row -- passes its own;
* `UsageProbe` -- whether an agent holds a device, so it is not reaped under the agent;
* `InputPause`, optional -- whether a person has paused agents' gestures on a device, where a host knows what
  SimMirror cannot: that someone has the real phone in their hand;
* `Policy` -- whether a scope may have a simulator, run commands, and install from which folders;
* `Authenticator` -- who is making a request: a person, an agent, or a screen socket;
* `FlowDriver` -- what a walkthrough is played on: a device, a page in a browser, whatever a host can look at and touch.

A host that lets a page change settings -- the viewer's settings panel, `server.settings_routes` -- also implements
`SettingsStore` (where each value comes from, and writing a change), `SettingsAuthenticator` (what the asker may do)
and, for the settings a page may not change alone, `Confirmations`. A host that keeps its own settings screens
implements none of them and does not mount that router.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from sim_mirror.scope import Scope

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.websockets import WebSocket

    from sim_mirror.config.model import SimConfig
    from sim_mirror.config.provenance import SettingOrigin
    from sim_mirror.flows.driver import FlowDeed, FlowJudged, FlowLook
    from sim_mirror.flows.model import Carried, Walkthrough
    from sim_mirror.protocol import PendingConfirmation


class ConfigSource(Protocol):
    def get(self, scope: Scope) -> SimConfig:
        """The scope's effective settings now. Called on every operation, so it should be cheap."""
        ...


class StateStore(Protocol):
    @property
    def owner_tag(self) -> str:
        """Names this host in pid files and device claims, so one host never reaps another's companions."""
        ...

    def builds_dir(self, scope: Scope) -> Path:
        """Where a scope's build logs and result bundles go."""
        ...

    def derived_data(self, scope: Scope) -> Path:
        """The DerivedData folder a scope's builds use."""
        ...

    def run_dir(self) -> Path:
        """Where companion sockets and pid files live. Keep it short: a unix socket's path may have 104 bytes."""
        ...

    def log_dir(self) -> Path: ...

    def claims_dir(self) -> Path:
        """Where device claims live. Every host on the Mac should share it, so they see each other's claims."""
        ...

    def ensure_dir(self, folder: Path) -> Path:
        """Make a folder for SimMirror's state, private to this user, and answer it."""
        ...


class DeviceMemory(Protocol):
    """Which device each scope uses, remembered by UDID -- never by name, which a person can change and two devices
    can share. `shared` asks for the device a whole group shares (``device.mode = "shared"``)."""

    def assigned(self, scope: Scope, shared: bool) -> str | None:
        """The UDID remembered for the scope, whether or not that device still exists."""
        ...

    def created(self, scope: Scope) -> set[str]:
        """The UDIDs of devices SimMirror created for this scope's host, which it may delete when asked."""
        ...

    def choose(self, scope: Scope, shared: bool, udid: str) -> None:
        """Remember a device a person picked."""
        ...

    def forget(self, scope: Scope, shared: bool) -> str | None:
        """Stop remembering the scope's device; answers the UDID it had."""
        ...

    def remember_created(self, scope: Scope, shared: bool, udid: str) -> None:
        """Remember a device SimMirror just created for the scope."""
        ...


class HeldDevice(Protocol):
    """What a usage probe is told about a device."""

    @property
    def udid(self) -> str: ...

    @property
    def group(self) -> str: ...

    @property
    def scopes(self) -> Collection[str]:
        """The ids of the scopes using the device."""
        ...


class UsageProbe(Protocol):
    def in_use(self, device: HeldDevice) -> bool:
        """Whether an agent holds the device right now, so it must not be reaped for being idle."""
        ...


class InputPause(Protocol):
    """A person's explicit "hands off" for agents: optional, for a host that can tell when its person is using a
    device SimMirror cannot see them use -- a real phone in their hand, whose touches never reach a viewer."""

    def paused(self, device: HeldDevice) -> bool:
        """Whether agents must keep their gestures off the device right now. Asked before each batch of steps and
        each gesture in it, so keep it cheap; a batch already under way stops before its next gesture."""
        ...


class FrameTimingSource(Protocol):
    """Frame timings a host measures inside the app -- a page's requestAnimationFrame intervals, long tasks and layout
    shifts, an app's own frame clock -- reported by `sim_motion` beside what its pictures show. Optional: without one,
    an Android app's own statistics are still read, and nothing else is."""

    async def begin(self, device: HeldDevice, app: str | None) -> None:
        """Start measuring: a capture is about to take its first picture. `app` is the app the agent named, if any."""
        ...

    async def end(self, device: HeldDevice, app: str | None) -> Mapping[str, Any] | None:
        """Stop measuring, and say what was measured since `begin` -- as `sim_mirror.api.analyse_motion` takes
        timings: ``frames``, ``janky_frames``, ``frame_ms``, ``missed_vsync``, ``long_tasks`` and ``layout_shifts``
        (times as ``at_ms`` from `begin`), ``source``, ``app`` and ``note`` -- or None when nothing was. An error is
        reported in the answer, never fails the capture."""
        ...


class FlowDriver(Protocol):
    """What a walkthrough is played on, for `flows.player.FlowPlayer`.

    A driver says what is on the screen and does what it is told; it decides nothing. The player finds what a step
    means, waits, and judges, so that one file has one meaning on every target. A method that cannot do what is asked
    raises `FlowTrouble` with why. Anything else it raises, and no answer for minutes, counts as the target having gone,
    and the walkthrough is then not judged.

    `open` and `close` stand around each try: a walkthrough that is tried again is opened again."""

    @property
    def can(self) -> Collection[str]:
        """Every word this driver knows: what a step does (`flows.schema.ACTS`, without ``use``), the rules it can judge
        (`flows.schema.RULES`), what a walkthrough may need (`flows.schema.NEEDS`), ``picture`` and ``log`` where it has
        them, and the host's own words. What is not among them is not judged, and never passed over in silence."""
        ...

    async def open(self, walkthrough: Walkthrough, values: Mapping[str, str]) -> Mapping[str, str] | None:
        """Bring the target to where the walkthrough begins, as it `needs`. `values` are what fills ``{name}`` so far;
        what this answers is added to them."""
        ...

    async def look(self, host: Mapping[str, Carried]) -> FlowLook:
        """What is on the screen now. `host` is what stands beside the step in the host's own words: another window."""
        ...

    async def do(self, deed: FlowDeed) -> None:
        """Do one thing, once. Raises ``moved`` before anything was done when the thing is not where it was."""
        ...

    async def check(self, rule: str, host: Mapping[str, Carried]) -> FlowJudged:
        """Whether a rule holds since it was last asked -- or, with an empty `rule`, the step of the host's own that
        `host` holds: done, or true. One that is not true yet is asked again while there is time."""
        ...

    async def settled(self) -> bool:
        """Whether the screen stands still and hears a press. True where the driver cannot tell."""
        ...

    async def relaunch(self) -> None:
        """Close the app and start it again."""
        ...

    async def picture(self) -> bytes | None:
        """The screen now, as a PNG or a JPEG. Asked for only with ``picture`` in `can`."""
        ...

    async def log(self) -> Sequence[str]:
        """The target's log since `open`. Asked for only with ``log`` in `can`."""
        ...

    async def close(self) -> None:
        """Let go of the target, and put back what `open` changed. Called once after each `open`, also after one that
        failed, and also when whoever plays it gave up."""
        ...


class Policy(Protocol):
    def area_enabled(self, scope: Scope) -> bool:
        """Whether the host offers a simulator to this scope at all."""
        ...

    def shells_allowed(self, scope: Scope) -> bool:
        """Whether this scope may run commands: builds and tests need it."""
        ...

    def install_roots(self, scope: Scope) -> tuple[Path, ...]:
        """The folders an app may be installed from."""
        ...

    def build_folder(self, scope: Scope) -> Path | None:
        """The folder a build looks for its Xcode project in; None where this scope builds nothing."""
        ...


@dataclass(frozen=True)
class Person:
    """A person using a viewer."""

    scope: Scope


@dataclass(frozen=True)
class Caller:
    """An agent calling a tool: its scope, a key that stays the same for its connection, the title viewers show, and
    the folders its client says it works in -- its MCP roots, first the one it works in most -- if it said."""

    scope: Scope
    key: str
    title: str
    roots: tuple[Path, ...] = ()
    #: The folder this agent's builds find their project in, where its host gives each agent its own -- the first its
    #: token names -- rather than the one `Policy.build_folder` gives its scope; None for that one. Used only while
    #: the policy gives the scope a build folder at all.
    home: Path | None = None
    #: The lane a call named -- one of several agents sharing this connection, keyed apart from it (`core.lanes`) --
    #: or None for the connection's own agent. The runtime sets it from the call; an `Authenticator` leaves it out.
    lane: str | None = None
    #: Whether this is a person at a viewer rather than an agent (`Runtime.press`): nobody is shown a pointer for them,
    #: they never wait for their own hand, and what limits agents does not limit them. The runtime sets it.
    person: bool = False


@dataclass(frozen=True)
class Admission:
    """A screen socket let in, and the scope its ticket opens."""

    scope: Scope


class Refused(Exception):
    """A request that is not let in, with the HTTP status (or WebSocket close code) and a message saying why."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class Authenticator(Protocol):
    async def person(self, request: Request, scope_id: str) -> Person:
        """The person behind an HTTP request for a scope. Raises `Refused`."""
        ...

    async def agent(self, request: Request) -> Caller:
        """The agent behind a tool call. Raises `Refused`."""
        ...

    async def admit_socket(self, websocket: WebSocket, scope_id: str) -> Admission:
        """Whether a screen socket for a scope may be accepted, before its ticket is read. Raises `Refused` with a
        WebSocket close code."""
        ...


@dataclass(frozen=True)
class SettingsEditor:
    """What a person asking about a scope's settings may do: read them, change them, and change the sensitive ones
    without a person confirming at the terminal."""

    scope: Scope
    may_write: bool = False
    may_write_sensitive: bool = False
    #: Whether a change may be for every scope, rather than this one only.
    may_write_every_scope: bool = True


#: What a settings refusal says when it names no setting's problem.
SETTINGS_REFUSED = "the change was refused"


class SettingsRefused(Exception):
    """A settings change refused before anything was written, with what is wrong with each setting, by path."""

    def __init__(self, errors: Mapping[str, str]) -> None:
        super().__init__(next(iter(errors.values()), SETTINGS_REFUSED))
        self.errors = dict(errors)


class SettingsAuthenticator(Protocol):
    async def settings_editor(self, request: Request, scope_id: str) -> SettingsEditor:
        """What the asker may do with a scope's settings. Raises `Refused` for someone who may not even read them."""
        ...


class SettingsStore(Protocol):
    def explain(self, scope: Scope) -> Mapping[str, SettingOrigin]:
        """Where each value the scope sees comes from, by flat key."""
        ...

    def change(self, scope: Scope | None, values: Mapping[str, Any], removed: Collection[str]) -> None:
        """Set values and put settings back, by path, for one scope or -- None -- every scope; all or none. Raises
        `SettingsRefused`. It blocks: the router runs it in a thread."""
        ...


class Confirmations(Protocol):
    """Sensitive changes waiting for a person to confirm them somewhere a page cannot reach, such as the terminal."""

    def request(self, scope: Scope, digest: str, summary: str) -> PendingConfirmation:
        """Hold a change -- known by its digest -- until it is confirmed; asked again for the same one, the same."""
        ...

    def confirm(self, digest: str, code: str) -> bool:
        """Whether the code confirms that change, spending it when it does."""
        ...
