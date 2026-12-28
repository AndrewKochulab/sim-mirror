# SPDX-License-Identifier: Apache-2.0
"""A walkthrough's driver for the devices SimMirror shows: a simulator, an iPhone, an Android device, a macOS app.

    player = FlowPlayer(DeviceDriver(runtime, Caller(scope, key="run-7", title="Walkthrough")), places=("iphone",))
    result = await player.run(walkthrough)

It looks and does through the `Runtime` its host already has, by the same code as an agent's calls, so what a step
means, what the viewer shows of it and what a device cannot do are one thing for both. It decides nothing: which thing
is meant, how long to wait and what counts as seen is the player's (`flows.player`).

**The device** is the one the scope or the caller chose, or the one named. None is made or started because a file is
played: with none chosen, or one that is switched off, it is ``no_device``. While it is played no agent may touch it,
and it is let go at the end. An agent that takes it all the same ends the walkthrough before the next thing is done: it
was not judged.

**A person's touch lets go of it.** One press in a viewer frees the device at once, also while the walkthrough is held
still, and ends it before the next thing is done, as a pause the host keeps does: it was not judged. A finger on a real
phone's own glass is not seen, unless the host pauses for it (`seams.InputPause`).

**Observe mode** is a matter of who may start it, which whoever offers walkthroughs to agents asks first.

**A file is not a person.** On a real device, and in a macOS app, only web addresses are opened (`FREE_LINKS`). Any
other link may call, write to somebody, pay or run a shortcut, so whoever plays the file names its kind first
(``open_links``).
"""

from __future__ import annotations

import asyncio
import io
import math
import re
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from typing import TYPE_CHECKING, Any, TypeVar

from PIL import Image

from sim_mirror.connectors.base import Capability
from sim_mirror.core.actions import SCROLL_WAYS, ActionError
from sim_mirror.core.codes import Code
from sim_mirror.core.conditions import ConditionRefused
from sim_mirror.core.drivers import Held
from sim_mirror.core.instance import READY, DeviceInstance, Driver
from sim_mirror.core.manager import SimulatorUnavailable
from sim_mirror.core.things import Spot
from sim_mirror.flows import app_errors
from sim_mirror.flows.driver import Box, FlowDeed, FlowJudged, FlowLook, FlowThing, FlowTrouble, Trouble
from sim_mirror.flows.model import Carried, Walkthrough
from sim_mirror.flows.schema import NEEDS, RULES, UNPROVED
from sim_mirror.perception.audit import EDGE_SLACK_PT, Finding
from sim_mirror.perception.occlusion import OCCLUDER_KINDS, STATUS_BAR
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.platform.identifiers import PHONE_PREFIX
from sim_mirror.seams import Caller
from sim_mirror.tools.audit import audit
from sim_mirror.tools.context import ToolContext, ready_device, require
from sim_mirror.tools.results import Result, ToolRefused
from sim_mirror.tools.schemas import CRASH_SINCE_S, LOG_LINES, LOG_SINCE_S

if TYPE_CHECKING:
    from sim_mirror.core.runtime import Runtime

T = TypeVar("T")

#: What every device can be asked to do. What it cannot after all says so when it is asked.
DOES = frozenset({"press", "hold", "scroll_to", "type", "keys", "drag", "swipe", "open", "relaunch"})
#: What only a pointer does.
POINTS = frozenset({"hover"})
#: What it can bring a device to before the first step. What this device or this app cannot after all, with why, it says
#: before anything is changed.
ARRANGES = frozenset(NEEDS) - frozenset(UNPROVED)
#: How old a look may be for what it showed to be touched without looking again.
FRESH_S = 0.5
#: How long the screen must hold still to be pressed, and how long one question about that may take.
STILL = {"settle_ms": 200, "timeout_ms": 700}
#: How far from the left edge a swipe back begins, and how far across the screen it goes.
EDGE_PT, ACROSS = 2.0, 0.8
#: The least room beside a window, in points, for a press there to be surely off it.
BESIDE_PT = 24.0
#: The strip at the top of the screen where a press lands on the status bar.
STATUS_PT = 60.0
#: How wide the picture kept of a screen is, in pixels.
PICTURE_WIDTH = 800
#: How far apart the lightest and the darkest of a picture may be for it to show nothing.
BLANK_LEVELS = 12
#: What a walkthrough calls a key, where SimMirror's steps call it something else.
KEYS = {"arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right", "del": "delete", "": "space"}
#: Why a step could not be played, for the player.
_WHY: Mapping[Code, Trouble] = {
    "person": "person",
    "changed": "moved",
    "unreadable": "unreadable",
    "unsupported": "cannot",
    "not_allowed": "cannot",
    "bad_arguments": "cannot",
    "not_chosen": "no_device",
    "unavailable": "gone",
    "not_ready": "gone",
    "shut_down": "gone",
    "busy": "gone",
    "held": "gone",
}
#: The links a file opens on a real device without a yes. Any other may do something outside the app being tested, to
#: somebody else or to the device itself -- a call, a message, a payment, a shortcut -- and nobody can list them all.
FREE_LINKS = frozenset({"http", "https"})
_KIND = r"[A-Za-z][A-Za-z0-9+.-]*"
_SCHEME = re.compile(rf"\A({_KIND}):")
#: The findings of an audit that say a page is badly laid out. What has no name is a fault of another kind.
LAYOUT = frozenset(
    {"small_target", "off_screen", "covered", "overlap"}
    | {"clamped_text", "horizontal_overflow", "fixed_off_viewport", "obscured"}
)
#: What a list scrolls on under, as it should.
_BARS = frozenset({*OCCLUDER_KINDS.values(), STATUS_BAR})
#: How long an app that is not stuck may take to say what is on its screen.
ANSWERS_S = 10.0
#: The buttons of what Android shows when an app no longer answers, whatever its language.
_NOT_ANSWERING = frozenset({"android:id/aerr_wait", "android:id/aerr_close"})
#: How far before the last time the log is read again, so that a line written late is not missed.
LOG_AGAIN_S = 3
PERSON = "a person touched the device, so it was let go"


def _trouble(message: str, code: Code | None) -> FlowTrouble:
    return FlowTrouble(message, _WHY.get(code, "failed") if code is not None else "failed")


def link_kinds(named: object) -> frozenset[str]:
    """The kinds of links in a list of them, ``tel`` or ``tel:``. Raises ValueError for anything else."""
    if isinstance(named, Collection) and not isinstance(named, (str, bytes)):
        kinds = [re.sub(r":(//)?\Z", "", kind).lower() if isinstance(kind, str) else "" for kind in named]
        if all(re.fullmatch(_KIND, kind) for kind in kinds):
            return frozenset(kinds)
    raise ValueError("a list of kinds of links, such as tel or notes")


class DeviceDriver:
    """A `sim_mirror.seams.FlowDriver` over one device of a `Runtime`.

    `caller` is who plays: its key and title are what other agents are told while the device is taken. `udid` names one
    of the scope's devices, where it is not the caller's own. `app` is launched where a file names none. `steal` takes a
    device another agent works on.

    `files` reads the pictures and messages a file names beside itself (`needs_beside`). `may_stay` lets a file do what
    no tool can take back afterwards: pictures in a simulator's library, a push message that arrived there.
    `open_links` names the kinds of links it may open on a real device beside `FREE_LINKS`: ``notes``, ``tel``."""

    def __init__(
        self,
        runtime: Runtime,
        caller: Caller,
        *,
        udid: str | None = None,
        app: str = "",
        steal: bool = False,
        files: Callable[[str], bytes] | None = None,
        may_stay: bool = False,
        open_links: Collection[str] = (),
    ) -> None:
        self.runtime = runtime
        self.caller = caller
        self._named = udid
        self._usual_app = app
        self._steal = steal
        self._files = files
        self._may_stay = may_stay
        self._open_links = link_kinds(open_links)
        #: The log's lines read so far, and when it was read last: what comes after is new (`_no_error`).
        self._read: Counter[str] = Counter()
        self._read_at = -math.inf
        #: What the app is started with, so that it speaks the language the file needs.
        self._launch_args: list[str] = []
        #: Whether this has the device, to be given back what it had.
        self._holding = False
        #: Whether pictures that stay were put in, for an earlier try.
        self._pictured: set[str] = set()
        #: What the device could not be given back. It stays written down, and is tried again.
        self.left: tuple[str, ...] = ()
        #: The app the file being played names, or the usual one.
        self.app = ""
        self._udid: str | None = None
        #: What it holds the device by: gone once somebody else has the device.
        self._hold: Driver | None = None
        #: Since when a person's touch ends it, on the runtime's clock, and when it was opened, by both clocks.
        self._since = self._opened = runtime.clock()
        self._opened_wall = 0.0
        self._looked_at = -math.inf
        self._things: tuple[FlowThing, ...] = ()
        #: Whether the screen was found to stand still since the last thing was done.
        self._still = False

    # -- what it can -------------------------------------------------------------------------------------------------

    @property
    def can(self) -> Collection[str]:
        """What this device can be asked: more while it is not known which it is, and then each step is asked again."""
        instance = self._instance()
        kind = instance.kind if instance is not None else None
        words = {*DOES, *ARRANGES, *RULES, "picture", "log"} - {"no-crash"}
        if kind in (None, "mac"):
            words |= POINTS
        if kind in (None, "simulator"):
            # Only a simulator's crash reports are on this Mac.
            words.add("no-crash")
        return frozenset(words)

    # -- the device --------------------------------------------------------------------------------------------------

    def _context(self) -> ToolContext:
        context = self.runtime.tool_context(self.caller)
        return context if self._udid is None else context.alone_on(self._udid)

    def _instance(self) -> DeviceInstance | None:
        if self._udid is None:
            return None
        return self.runtime.manager.instance(self.caller.scope, self._udid)

    def _device(self) -> DeviceInstance:
        """The device, asked before each look and each act: unless it went away, somebody took it, or a person put a
        hand on it, which let go of it (`DeviceInstance.touched`)."""
        instance = self._instance()
        if instance is None or instance.state != READY or instance.session is None:
            why = instance.reason if instance is not None and instance.reason else "it is not running any more"
            raise FlowTrouble(f"the device went away: {why}", "gone")
        if instance.person_touch_at > self._since:
            raise FlowTrouble(PERSON, "person")
        if instance.driver is not self._hold:
            who = f"{instance.driver.title} took the device" if instance.driver is not None else "the device was let go"
            raise FlowTrouble(who, "gone")
        if instance.busy:
            raise FlowTrouble(f"the device is busy: {instance.busy}", "gone")
        return instance

    async def open(self, walkthrough: Walkthrough, values: Mapping[str, str]) -> Mapping[str, str] | None:
        """Take the device, bring it to what the file needs, and start the file's app anew, so that each try begins
        alike. Without an app it begins where the device is."""
        instance = await self._take()
        self.app = walkthrough.app or self._usual_app
        then = await self._arrange(instance, walkthrough)
        if self.app and "no-error-in-log" in walkthrough.always:
            try:
                await self._read_log(instance, anew=True)
            except DeviceControlError as exc:
                raise FlowTrouble(f"the app's log could not be read: {exc}", "cannot") from exc
        if self.app:
            await self._launch()
        if then is not None:
            await self._tool(then())
        return None

    async def _arrange(
        self, instance: DeviceInstance, walkthrough: Walkthrough
    ) -> Callable[[], Awaitable[None]] | None:
        """What the file needs. Answers what is to be done once the app runs."""
        needs, manager = walkthrough.needs, self.runtime.manager
        conditions, control = manager.conditions, manager.control(instance)
        # Of a walkthrough that was ended in the middle, by a program that is gone.
        await self._put_back(instance)
        arranged = await self._tool(
            conditions.arrange(
                instance, control, needs, self.app,
                beside=self._files, may_stay=self._may_stay, had_photos=instance.udid in self._pictured,
            )
        )  # fmt: skip
        self._launch_args = arranged.launch
        if needs.photos:
            self._pictured.add(instance.udid)
        if needs.appearance:
            manager.appearance_is(instance, needs.appearance)
        return arranged.then

    @staticmethod
    async def _tool(asked: Awaitable[T]) -> T:
        """What a device's tool is asked before the first step: nothing it cannot do is the app's fault."""
        try:
            return await asked
        except (ConditionRefused, DeviceControlError, OSError, ValueError) as exc:
            raise FlowTrouble(f"what the file needs could not be arranged: {exc}", "cannot") from exc

    async def _put_back(self, instance: DeviceInstance) -> None:
        manager = self.runtime.manager
        looked = "appearance" in manager.conditions.left(instance.udid)
        self.left = tuple(await manager.conditions.put_back(instance, manager.control(instance)))
        if looked:
            instance.appearance = None
            await manager.read_appearance(instance)

    async def keep_state(self, name: str) -> None:
        """Keep what the driver's `app` wrote on the device under a name, for files with ``needs: { state: <name> }``
        there. The app is closed for it. Not while a file is played."""
        if not self._usual_app:
            raise FlowTrouble("say whose state it is: the driver was given no app", "cannot")
        try:
            instance = await self._take()
            await self._put_back(instance)
            manager = self.runtime.manager
            await self._tool(manager.conditions.keep_state(instance, manager.control(instance), self._usual_app, name))
        finally:
            await self.close()

    async def _take(self) -> DeviceInstance:
        """The device, held so that no agent touches it."""
        runtime, scope = self.runtime, self.caller.scope
        why = await runtime.refusal(scope)
        if why:
            raise FlowTrouble(why, "no_device")
        self._udid = self._named
        wanted = self._context().udid
        try:
            instance = await self._running(wanted)
            self._udid = instance.udid
            context = self._context()
            instance = await ready_device(context)
            require(context, instance, (Capability.ELEMENT_TREE,), "a walkthrough")
            if instance.busy:
                raise ToolRefused(f"the device is busy: {instance.busy}", "busy")
            self._hold = runtime.hold(self.caller, instance, steal=self._steal)
        except (SimulatorUnavailable, ToolRefused, Held) as exc:
            raise FlowTrouble(str(exc), "no_device") from exc
        self._since = self._opened = runtime.clock()
        self._opened_wall = time.time()
        self._holding, self._launch_args = True, []
        self._acted()
        return instance

    async def _running(self, udid: str | None) -> DeviceInstance:
        """The device as it runs, SimMirror's hands put on one that runs without it. None is started: a macOS app is,
        since that is what a file starts there."""
        manager, scope = self.runtime.manager, self.caller.scope
        instance = await manager.as_it_runs(scope, udid)
        if instance is not None:
            return instance
        off = await manager.switched_off(scope, udid)
        if off is not None and off["kind"] != "mac":
            raise ToolRefused(f"{off['name']} is switched off, and playing a file starts no device", "unavailable")
        return await manager.ensure(scope, udid, unchosen="ask")

    async def close(self) -> None:
        """Give the device back what it had, and let go of it. It stays on, and the app as it is where nothing of it was
        changed. What cannot be put back is in `left` and stays written down for the next time."""
        instance, holding, self._holding = self._instance(), self._holding, False
        try:
            if instance is not None and holding:
                await self._put_back(instance)
        finally:
            self.runtime.drivers.release(self._hold, self.runtime.manager.instances())

    # -- looking -----------------------------------------------------------------------------------------------------

    def _acted(self) -> None:
        """What was seen before is not what there is now."""
        self._looked_at, self._still = -math.inf, False

    async def look(self, host: Mapping[str, Carried]) -> FlowLook:
        return FlowLook(await self._look(self._device()))

    async def _look(self, instance: DeviceInstance) -> tuple[FlowThing, ...]:
        most = self.runtime.config.get(self.caller.scope).snapshot_max_elements
        began = self.runtime.clock()
        try:
            self._things = tuple(await self.runtime.actions.things(instance, self.caller, most))
        except ActionError as exc:
            raise _trouble(str(exc), exc.code) from exc
        self._looked_at = began
        return self._things

    async def settled(self) -> bool:
        """Whether nothing on the screen moves; asked again only once something was done."""
        instance = self._device()
        if not self._still:
            try:
                waited = await self.runtime.actions.wait(instance, self.caller, STILL)
            except ActionError as exc:
                raise _trouble(str(exc), exc.code) from exc
            self._still = waited.met
        return self._still

    async def picture(self) -> bytes | None:
        instance = self._instance()
        if instance is None or Capability.SCREENSHOT not in instance.capabilities:
            return None
        try:
            [shot] = await self.runtime.actions.screenshots(instance, self.caller, width=PICTURE_WIDTH)
        except ActionError as exc:
            raise _trouble(str(exc), exc.code) from exc
        return shot.jpeg

    # -- doing -------------------------------------------------------------------------------------------------------

    async def do(self, deed: FlowDeed) -> None:
        instance = self._device()
        if deed.verb == "open":
            self._may_open(instance, deed.words)
            await self._app("open_url", url=deed.words)
        else:
            for thing in (deed.thing, deed.to):
                if thing is not None:
                    await self._is_there(instance, thing)
            await self._played(instance, self._step(instance, deed), secret=deed.secret)
        self._acted()
        # What came of it is the player's to see. That a person took the device meanwhile is said now.
        self._device()

    def _may_open(self, instance: DeviceInstance, link: str) -> None:
        """Refuse a link that may reach somebody else, where there is somebody to reach."""
        found = _SCHEME.match(link)
        scheme = found[1].lower() if found else ""
        real = instance.kind in ("physical", "mac") or (
            instance.kind == "android" and instance.udid.startswith(f"{PHONE_PREFIX}-")
        )
        if real and scheme not in FREE_LINKS | self._open_links:
            which = f"{scheme}: links" if scheme else "links that do not say of what kind they are"
            raise FlowTrouble(
                f"{which} may reach outside the app, and {instance.name} is a real device: whoever plays the file must "
                f"say that it may open {scheme or 'them'}",
                "cannot",
            )

    async def _is_there(self, instance: DeviceInstance, thing: FlowThing) -> None:
        """Refuse a thing that is not where the last look had it, looking again once that is not fresh."""
        if self.runtime.clock() - self._looked_at > FRESH_S:
            await self._look(instance)
        if thing not in self._things:
            raise FlowTrouble(f"{thing.name or thing.kind} is not where it was", "moved")

    async def _played(self, instance: DeviceInstance, step: Mapping[str, Any], *, secret: bool = False) -> None:
        try:
            acted = await self.runtime.actions.perform(
                instance, self.caller, [dict(step)], snapshot="none", secret=secret, ask_first=self._device
            )
        except ActionError as exc:
            raise _trouble(str(exc), exc.code) from exc
        if acted.failed:
            last = acted.played[-1]
            raise _trouble(last.said, last.code)

    def _step(self, instance: DeviceInstance, deed: FlowDeed) -> dict[str, Any]:
        """The step of `sim_act` that does this."""
        verb, mac = deed.verb, instance.kind == "mac"
        at = None if deed.thing is None else self._beside(instance, deed.thing) if deed.beside else _at(deed.thing)
        if verb == "press":
            if deed.holding == "right":
                return {"right_click": at}
            return {"tap": at, **({"modifiers": [deed.holding]} if deed.holding else {})}
        if verb in ("hold", "hover"):
            return {"long_press" if verb == "hold" else "hover": at}
        if verb == "type":
            # What a field held is replaced: a walkthrough says what stands in it afterwards.
            return {"type": deed.words, **({} if at is None else {"into": at, "clear": True})}
        if verb == "keys":
            return {"keys": " ".join(_chord(key) for key in deed.keys)}
        if verb == "drag":
            assert deed.to is not None, "a drag ends somewhere"
            return {"drag": {"path": [at, _at(deed.to)]}}
        assert instance.interface is not None, "a device that is ready has a screen"
        screen = instance.interface.screen
        middle = [screen.width_pt / 2, screen.height_pt / 2]
        if verb == "scroll_to":
            return {"swipe": {"from": middle, "direction": SCROLL_WAYS[deed.words]}}
        if verb == "swipe" and deed.words != "back":
            return {"swipe": {"from": at or middle, "direction": deed.words}}
        if verb == "swipe" and instance.kind == "android":
            return {"press": "back"}
        if verb == "swipe" and not mac:
            across = [screen.width_pt * ACROSS, middle[1]]
            return {"swipe": {"from": [EDGE_PT, middle[1]], "to": across}}
        raise FlowTrouble(f"{verb} {deed.words}".rstrip() + " is nothing this device does", "cannot")

    @staticmethod
    def _beside(instance: DeviceInstance, thing: FlowThing) -> list[float]:
        """Where a press lands beside a window and on the screen: in the widest room there is around it."""
        assert instance.interface is not None, "a device that is ready has a screen"
        screen = instance.interface.screen
        if thing.box is None:
            raise FlowTrouble(f"nobody can tell where {thing.name or thing.kind} ends", "cannot")
        spot = _outside(thing.box, float(screen.width_pt), float(screen.height_pt))
        if spot is None:
            raise FlowTrouble(f"{thing.name or thing.kind} leaves no room beside it", "cannot")
        return spot

    # -- the app ----------------------------------------------------------------------------------------------------

    async def _app(self, action: str, **arguments: Any) -> dict[str, Any]:
        """One of `sim_app`'s actions on this device, and the fields it answers."""
        found: Result = await self.runtime.tools.call("sim_app", {"action": action, **arguments}, self._context())
        fields: dict[str, Any] = found.get("structuredContent") or {}
        if found.get("isError"):
            raise _trouble(str(found["content"][0]["text"]), fields.get("code"))
        return fields

    async def _launch(self) -> None:
        given = {"args": self._launch_args} if self._launch_args else {}
        await self._app("launch", bundle_id=self.app, relaunch=True, **given)
        self._acted()

    async def relaunch(self) -> None:
        self._device()
        if not self.app:
            raise FlowTrouble("the file names no app to start again", "cannot")
        await self._launch()

    async def log(self) -> Sequence[str]:
        """What the app wrote since it was opened -- without an app, what went wrong on the device."""
        if self._instance() is None:
            return ()
        since = _within(LOG_SINCE_S, self._elapsed())
        named = {"bundle_id": self.app} if self.app else {}
        found = await self._app("logs", since_s=since, lines=LOG_LINES[1], **named)
        return [str(line) for line in found.get("lines", ())]

    def _elapsed(self) -> float:
        return self.runtime.clock() - self._opened

    # -- rules ------------------------------------------------------------------------------------------------------

    async def check(self, rule: str, host: Mapping[str, Carried]) -> FlowJudged:
        instance = self._device()
        if rule == "no-crash":
            return await self._no_crash()
        if rule == "not-blank":
            return await self._not_blank(instance)
        if rule == "no-error-in-log":
            return await self._no_error(instance)
        if rule == "no-layout-fault":
            return await self._no_layout_fault(instance)
        if rule == "not-stuck":
            return await self._not_stuck(instance)
        raise FlowTrouble(f"{rule or 'a step of the host’s own'} is nothing this driver knows", "cannot")

    async def _no_crash(self) -> FlowJudged:
        """Whether no app -- this one, where the file names one -- crashed since it was opened. A report does not say on
        which simulator."""
        named = {"bundle_id": self.app} if self.app else {}
        found = await self._app("crashes", since_s=_within(CRASH_SINCE_S, self._elapsed() + 1), **named)
        crashes = [crash for crash in found.get("crashes", ()) if crash["at"] >= self._opened_wall]
        if not crashes:
            return FlowJudged(True)
        return FlowJudged(False, f"{crashes[-1]['app']} crashed: {crashes[-1]['ended']}")

    async def _read_log(self, instance: DeviceInstance, *, anew: bool = False) -> list[str]:
        """The app's lines that were not read before, and from now on are. With `anew` all there is counts as old."""
        now = self.runtime.clock()
        last = self._read_at if math.isfinite(self._read_at) else self._opened
        since = LOG_AGAIN_S if anew else math.ceil(now - last) + LOG_AGAIN_S
        control = self.runtime.manager.control(instance)
        lines = await control.logs(instance.udid, since_s=max(since, LOG_SINCE_S[0]), bundle_id=self.app)
        read = Counter(lines)
        new = list((read - self._read).elements())
        # What is read again next time is among the lines of this time.
        self._read, self._read_at = read, now
        return new

    async def _no_error(self, instance: DeviceInstance) -> FlowJudged:
        """Whether the app wrote no error of its own since it was opened. What Apple's own parts write into an app's log
        is no fault of the app's (`flows.app_errors`)."""
        if not self.app:
            return FlowJudged(None, "the file names no app whose log could be read")
        try:
            wrong = [line for line in await self._read_log(instance) if app_errors.is_error(line)]
        except DeviceControlError as exc:
            return FlowJudged(None, f"the log could not be read: {exc}")
        if not wrong:
            return FlowJudged(True)
        more = f", and {len(wrong) - 1} more" if len(wrong) > 1 else ""
        return FlowJudged(False, f"the log has an error: {app_errors.short(wrong[0])}{more}")

    async def _no_layout_fault(self, instance: DeviceInstance) -> FlowJudged:
        """Whether nothing is cut off at a side, covered, on top of something else or too small to press."""
        try:
            found = await audit(self._context(), instance)
        except (ActionError, ToolRefused, DeviceControlError) as exc:
            return FlowJudged(None, f"the screen could not be checked: {exc}")
        wrong = [finding for finding in found.findings if _layout_fault(finding)]
        if not wrong:
            return FlowJudged(True)
        more = f", and {len(wrong) - 1} more" if len(wrong) > 1 else ""
        return FlowJudged(
            False, f"{wrong[0].label or wrong[0].ref or 'something'} is laid out badly: {wrong[0].message}{more}"
        )

    async def _not_stuck(self, instance: DeviceInstance) -> FlowJudged:
        """Whether the app still says what is on its screen. It is asked on the thread that also takes presses."""
        try:
            things = await asyncio.wait_for(self._look(instance), ANSWERS_S)
        except asyncio.TimeoutError:
            return FlowJudged(False, f"the app did not answer within {ANSWERS_S:g} s")
        except FlowTrouble as trouble:
            return FlowJudged(None, f"nobody can tell whether the app answers: {trouble}")
        if any(thing.id in _NOT_ANSWERING for thing in things):
            return FlowJudged(False, "the device says that the app does not answer")
        return FlowJudged(True)

    async def _not_blank(self, instance: DeviceInstance) -> FlowJudged:
        """Whether the screen shows something: a word, or a picture that is not all one colour."""
        if any(thing.name or thing.value for thing in await self._look(instance) if thing.kind != "group"):
            return FlowJudged(True)
        picture = await self.picture()
        if picture is None:
            return FlowJudged(None, "nothing on the screen says anything, and it cannot be pictured")
        with Image.open(io.BytesIO(picture)) as image:
            levels = [level for level, count in enumerate(image.convert("L").histogram()) if count]
        if levels[-1] - levels[0] > BLANK_LEVELS:
            return FlowJudged(True)
        return FlowJudged(False, "the screen is blank")


def _layout_fault(finding: Finding) -> bool:
    """Whether what an audit found is a fault of the page. A list goes on under a bar and past the foot of the screen:
    that is how it scrolls."""
    if finding.kind not in LAYOUT:
        return False
    if finding.kind == "covered":
        return finding.measured.get("covered_by") not in _BARS
    past = finding.measured.get("past")
    if finding.kind == "off_screen" and isinstance(past, dict):
        return finding.severity != "info" and max(past.get("left", 0), past.get("right", 0)) > EDGE_SLACK_PT
    return True


def _at(thing: FlowThing) -> list[float]:
    spot = thing.key
    if not isinstance(spot, Spot):
        raise FlowTrouble(f"{thing.name or thing.kind} is not on the screen", "moved")
    return [spot.x, spot.y]


def _chord(key: str) -> str:
    """A key as a step of `sim_act` names it: ``Meta+k`` is ``Meta+k`` there too, ``ArrowDown`` is ``down``."""
    *held, last = key.split("+") if len(key) > 1 else [key]
    return "+".join([*held, KEYS.get(last.strip().lower(), last)])


def _within(bounds: tuple[int, int], seconds: float) -> int:
    return min(max(math.ceil(seconds), bounds[0]), bounds[1])


def _outside(box: Box, width: float, height: float) -> list[float] | None:
    """The middle of the widest strip between a window and the screen's edges, below the status bar."""
    left, top, right, bottom = box[0], box[1], box[0] + box[2], box[1] + box[3]
    across = min(max((left + right) / 2, 1.0), width - 1)
    down = min(max((top + bottom) / 2, STATUS_PT), height - 1)
    rooms: list[tuple[float, list[float]]] = [
        (top - STATUS_PT, [across, (STATUS_PT + top) / 2]),
        (height - bottom, [across, (bottom + height) / 2]),
        (left, [left / 2, down]),
        (width - right, [(right + width) / 2, down]),
    ]
    room, spot = max(rooms, key=lambda one: one[0])
    return spot if room >= BESIDE_PT else None
