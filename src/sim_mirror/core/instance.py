# SPDX-License-Identifier: Apache-2.0
"""One running device: its state, who watches it, and what a viewer is told about it.

A device is one instance however many scopes use it (``shared`` mode puts a whole group on one), keyed by its UDID.
Its state is what a viewer shows:

* ``booting`` -- being booted, waited for, and given its connector;
* ``ready`` -- streaming and, when its connector can, taking input;
* ``stalled`` -- running, but its screen source is failing and retrying, or its connector stopped and is being
  started again;
* ``failed`` -- could not be started, or its connector stopped and would not start again; starting it again starts
  from scratch;
* ``stopped`` -- gone; the last thing a socket is told before it closes.

Its **driver** is the agent that last changed it through a tool -- a tap, an app launched -- and when (`Driver`): what
lets one agent drive it at a time, and tells another that it also did (`core.drivers`).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, cast

from sim_mirror.connectors.base import Capability, DeviceSession, Screen
from sim_mirror.core.device_changes import DeviceChanges
from sim_mirror.core.events import EventBus
from sim_mirror.core.frames import FrameHub
from sim_mirror.core.text_overlay import TextOverlay
from sim_mirror.core.tickets import TicketBook
from sim_mirror.perception.orientation import PORTRAIT, Interface, Orientation
from sim_mirror.protocol import (
    Appearance,
    AppHierarchy,
    Connection,
    Device,
    DeviceKind,
    DeviceState,
    PanelButton,
    ReasonAbout,
    ReasonCode,
    RecordingState,
)
from sim_mirror.reasons import Reason, about_of, code_of, joined, reason_heard
from sim_mirror.scope import Scope

BOOTING, READY, STALLED, FAILED, STOPPED = "booting", "ready", "stalled", "failed", "stopped"
#: The states in which a device holds memory and counts against ``device.max_booted``.
LIVE = frozenset({BOOTING, READY, STALLED})

#: Closes one open screen socket, with a WebSocket close code and a reason.
Closer = Callable[[int, str], Awaitable[None]]


@dataclass
class Driver:
    """The agent driving a device: whose scope and connection, the title viewers show for it, since when -- on the
    runtime's clock, and as this Mac's time of day -- when its last call that changed the device was made, and how many
    of its calls are under way: a device is held while one is, however long it runs."""

    scope: str
    key: str
    title: str
    since: float
    since_wall: float
    last_call: float
    calls: int = 0
    #: Whether a person drives it, for a check of theirs that takes a while: no agent takes the device from them.
    person: bool = False
    #: Whether one long piece of work has it to itself -- a walkthrough -- so that even this agent's other calls wait.
    sole: bool = False


class NamedDevice(Device):
    """A device as a viewer is told about it, with the name of its reason (`sim_mirror.reasons`)."""

    code: ReasonCode | None
    about: ReasonAbout | None


class RecordingUnderWay(Protocol):
    """A recording of the device's screen: what its viewers are told of it, the touches it is told of, and its end."""

    def state(self, now: float) -> RecordingState: ...

    def agent(self, kind: str, points: Sequence[tuple[float, float]], duration: float, lead: float) -> None:
        """An agent's gesture, its points in the device's points, landing `lead` seconds from now."""
        ...

    def person(self, phase: str, x: float, y: float) -> None:
        """A person's finger, in the device's points: down, moved, or lifted."""
        ...

    async def end(self) -> None:
        """Stop because the device is let go; what was recorded is still kept."""
        ...


@dataclass(eq=False)
class DeviceInstance:
    udid: str
    name: str
    runtime: str
    #: The scope whose settings the device follows: the one that brought it up, handed on to another scope using it
    #: when that one lets go or is switched off.
    owner: Scope
    developer_dir: str
    #: The ids of the scopes using this device: one, or a whole group's in ``shared`` mode.
    scopes: set[str]
    #: Whether SimMirror made the device (and so may delete it when a person asks).
    created: bool
    #: The connector that drives the device.
    connector: str
    capabilities: frozenset[Capability]
    #: Why a lesser connector than asked for drives this device, or what its session says it cannot do and what would
    #: let it; None otherwise.
    fallback_reason: str | None = None
    #: The note of the session it was last attached with, so a note that no longer holds goes with that session.
    session_note: str | None = None
    #: The connector the settings chose when the device came up: `connector`, unless it could not reach the device and
    #: ``auto`` went on to the next. A device is moved only when the settings choose another.
    chosen: str = ""
    state: str = BOOTING
    reason: str | None = None
    since: float = 0.0
    last_used: float = 0.0
    #: Whether SimMirror booted it, and so may shut it down again.
    booted_by_us: bool = False
    session: DeviceSession | None = None
    #: The device's screen, in its own portrait points: what the connector, its touches and the viewer use.
    screen: Screen | None = None
    #: Which way the app in front was turned on the screen when it was last read: the interface agents work in.
    orientation: Orientation = PORTRAIT
    #: The screen as the screenshot read for its last snapshot showed it, when one was: simctl's turns with the device,
    #: so a device turned after it was described is shown landscape. None for the screen described.
    pictured: Screen | None = None
    hub: FrameHub | None = None
    busy: str | None = None
    #: The app in front sharing its view hierarchy, as an agent's last snapshot read it.
    app_hierarchy: AppHierarchy | None = None
    #: When a person last touched the screen, so an agent's gesture waits for their hand to lift.
    person_touch_at: float = float("-inf")
    tickets: TicketBook = field(default_factory=TicketBook)
    events: EventBus = field(default_factory=EventBus)
    #: The text viewers outline over the screen, told on `events`.
    text: TextOverlay = field(init=False)
    #: Each open screen socket's closer, and the id of the scope that opened it.
    sockets: dict[Closer, str] = field(default_factory=dict)
    #: The scopes using this device, by id -- `scopes` as `Scope`s, so each can be asked about on its own.
    members: dict[str, Scope] = field(default_factory=dict)
    input_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    #: Held while the device's session is attached or started over -- which can take minutes for WebDriverAgent -- in
    #: place of the manager's own lock, so other devices go on meanwhile and a second start-over waits for the first.
    #: The manager gives every instance of one device the same lock, so one that replaces an ended instance is
    #: attached only once a start-over still under way for that one is done.
    session_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    task: asyncio.Task[None] | None = None
    #: Starting a stopped connector again, while that is being tried.
    recovery: asyncio.Task[None] | None = None
    #: Asking whether the device was shut down outside SimMirror after its screen failed, and when that was last asked.
    gone_check: asyncio.Task[bool] | None = None
    gone_checked_at: float = float("-inf")
    #: The pid each app was last launched with here. simctl answers a launch of an app still running with the pid it
    #: already has, and brings it to the front without starting it again -- which only this can tell apart.
    launched: dict[str, int] = field(default_factory=dict)
    #: A simulator on this Mac, or a real device connected to it.
    kind: DeviceKind = "simulator"
    #: How a real device reaches this Mac; None for a simulator.
    connection: Connection | None = None
    #: What SimMirror changed about how the device looks and where it is, to be put back.
    changes: DeviceChanges = field(default_factory=DeviceChanges)
    #: Whether ``device.status_bar`` gave the device its demo status bar, to be taken away when it ends.
    demo_status_bar: bool = False
    #: The recording of the device's screen under way, if one is.
    recording: RecordingUnderWay | None = None
    #: Whether the device is light or dark, as SimMirror last read or set it; None until it knows.
    appearance: Appearance | None = None
    #: The agent that last changed the device through its tools; None until one has.
    driver: Driver | None = None
    #: What SimMirror set on the device that its tool cannot read back -- a simulated location -- by what it is, in
    #: words: `core.device_state` says it, as nothing else can.
    overrides: dict[str, str] = field(default_factory=dict)
    #: The way SimMirror last turned the device (`AgentActions.rotate`); None until it has. It settles which side an
    #: interface lies on when accessibility cannot tell (`perception.readers.settled`).
    turned: Orientation | None = None
    #: What reads a web view's console on the device, for a timeline (`core.timeline.WebConsole`): set by a reader of
    #: the web view's inspector while it is attached; None where nothing reads one.
    web_console: Any = None

    def touched(self, now: float) -> None:
        """A person put a hand on it: an agent's next gesture waits for them, and one long piece of work that had it to
        itself has it no longer."""
        self.person_touch_at = now
        if self.driver is not None and self.driver.sole:
            self.driver = None

    def carry(self, before: DeviceInstance) -> None:
        """Go on from this device as it was before its session was made anew, as a macOS app's is with each start: who
        drives it still does, unless somebody took it in between, and a person's hand on it is not forgotten."""
        touch = self.person_touch_at
        if self.driver is None:
            self.driver = before.driver
        if touch > before.person_touch_at:
            self.touched(touch)
        else:
            self.person_touch_at = before.person_touch_at

    def __post_init__(self) -> None:
        self.members.setdefault(self.owner.id, self.owner)
        self.text = TextOverlay(self.events)

    @property
    def group(self) -> str:
        return self.owner.group

    @property
    def interface(self) -> Interface | None:
        """The screen as the app in front lies on it, as it was last read; None before the device is ready."""
        return None if self.screen is None else Interface(self.pictured or self.screen, self.orientation)

    @property
    def viewers(self) -> int:
        return len(self.sockets)

    @property
    def live(self) -> bool:
        return self.state in LIVE

    @property
    def buttons(self) -> tuple[PanelButton, ...]:
        """The hardware buttons that can be pressed on the device now: none until it is attached."""
        return () if self.session is None else self.session.pressable

    @property
    def live_note(self) -> str | None:
        """What a person should know about how the device is reached now: why a lesser connector drives it, or what its
        session cannot do -- then what the helper its session runs last said went wrong since it started."""
        session = self.session
        said = session.last_error() if session is not None and session.last_error is not None else None
        helper = Reason(f"Its screen's helper said: {said}", reason_heard(said)) if said else None
        return joined(filter(None, (self.fallback_reason, helper))) or None

    @property
    def may_shut_down(self) -> bool:
        """Whether ending this device may shut it down: SimMirror booted it, or made it.

        Making it is remembered on disk; booting it only by this process, so without the first a device SimMirror made
        and booted would stay booted -- 2-3 GB -- after every restart.
        """
        return self.booted_by_us or self.created

    def describe(self, now: float) -> NamedDevice:
        """What a viewer and the status route say about this device."""
        screen = self.screen
        return {
            "udid": self.udid,
            "name": self.name,
            "runtime": self.runtime,
            "state": cast(DeviceState, self.state),
            "reason": self.reason,
            "code": code_of(self.reason),
            "about": about_of(self.reason),
            "since_ms": max(0, round((now - self.since) * 1000)),
            "viewers": self.viewers,
            "busy": self.busy,
            "created": self.created,
            "booted_by_us": self.booted_by_us,
            "screen": None
            if screen is None
            else {
                "points": {"w": screen.width_pt, "h": screen.height_pt},
                "pixels": {"w": screen.width_px, "h": screen.height_px},
                "scale": screen.scale,
            },
            "app_hierarchy": self.app_hierarchy,
            "kind": self.kind,
            "connection": self.connection,
            "buttons": list(self.buttons),
            "recording": None if self.recording is None else self.recording.state(now),
            "appearance": self.appearance,
        }
