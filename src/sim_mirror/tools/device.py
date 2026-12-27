# SPDX-License-Identifier: Apache-2.0
"""`sim_device`: which device, switching to another, starting it, restarting it, stopping it, and how it looks and where
it is.

An agent lists the devices its scope could use -- this Mac's simulators, the iPhones and iPads connected to it, then
the Android emulators and phones -- and switches to one, as a person does in the viewer's picker; a real iPhone only
while ``real_devices.agents_choose`` lets agents pick one, an Android phone only while ``android.agents_choose`` does.
Under ``device.selection = "agent"`` the device it switches to is its own (`core.selections`): other agents keep
theirs, and the scope's own device -- the one its viewer shows, which follows -- moves with it only while it is the
only live agent of its scope, or when it passes ``default: true``. The device it leaves is let go when nobody else
works on it, nothing builds on it and it is not the scope's own. ``list`` says which device is the agent's, which is
the scope's own, and which other agents work on. Under ``device.selection = "scope"`` a switch moves every agent of
the scope, and whoever watches.

A real device -- an iPhone or an Android phone -- is never powered on, restarted or shut down by SimMirror, and what
it says does not pretend otherwise: ``boot`` opens a session on it -- the screen, and touch where it is set up -- and
``restart`` starts that session over, leaving the device as it is. A simulator's or an emulator's ``restart`` still
shuts it down and boots it again.

What an agent changes about how the device looks -- light or dark, its status bar, text size, contrast, reduce motion
-- or where it believes it is goes through the device's change ledger (`core.device_changes`), so a real device gets
back what it had when it is let go (`core.device_settings`, which a person's route shares). Each change needs its
capability, so a device whose tool cannot make it refuses before anything is asked of it.

``rotate`` turns a simulator as Simulator.app's Device > Rotate does (`AgentActions.rotate`), through a connector that
can -- the native one -- and an Android device by its display, put back when it is let go; never a real iPhone, which
is turned in the hand. ``to`` names the way the app's interface
should lie, as snapshots say it, not the way UIKit names the device: a device turned landscape left shows its
interface landscape right. The answer says how the app on screen was then read lying, which is not always as asked: an
app that runs only upright stays portrait.

``health`` says whether the device can be seen, read and touched now -- each asked of the device itself, a screenshot
taken, its screen read once within `HEALTH_READ_S` and WebDriverAgent asked whether it answers, rather than taken from
what was set up -- so an agent checks once before a run of steps, and stops to tell the person when it cannot, rather
than finding out step by step. Each thing it says is a ``key: value`` line, always there and in the same order: the
text reader's state, the device's note -- its cable capture down, a permission macOS withheld -- even when touch works,
and the last error of what drives it.

``info`` ends with the version of SimMirror answering, and ``list`` with the last error of what drives each real
device that has had one, so an agent can tell a person why a device it cannot pick cannot be.

``stop`` ends this scope's session on its device -- the screens closed, the connector's companion stopped -- and, with
``shutdown``, shuts a simulator down too. Never a real device: SimMirror does not shut down or power off hardware, and
a stop says it was left on. Nor a simulator another scope still uses, which keeps running for it -- nor one another
live agent works on: the agent stopping only lets go of it.

While other agents of its scope work too, ``info`` also names the agent asking, as viewers and other agents see it --
its client, and the label its session was started with (``SIM_MIRROR_AGENT_LABEL``) -- and the other agents working
on its device.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import Any

from sim_mirror._version import __version__
from sim_mirror.connectors.base import Capability, ConnectorError, DeviceSession
from sim_mirror.core.device_settings import CHANGES, SettingRefused
from sim_mirror.core.device_state import BASELINE_KEYS, Baselines, DeviceState, gather, reset
from sim_mirror.core.instance import READY, STALLED, DeviceInstance
from sim_mirror.core.manager import SimulatorUnavailable
from sim_mirror.core.selections import Selections
from sim_mirror.perception.orientation import Orientation
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.platform.identifiers import PHONE_PREFIX, build_destination, kind_of
from sim_mirror.protocol import DeviceChoice
from sim_mirror.tools.answers import device_fields
from sim_mirror.tools.context import ToolContext, answer, flag_arg, make_tool, ready_device, require
from sim_mirror.tools.results import SHUT_DOWN, Result, ToolRefused
from sim_mirror.tools.schemas import BASELINE_ACTIONS, DEVICE_ACTIONS, ROTATIONS

#: How big and how good the screenshot `sim_device health` takes to see the screen is: small, as only that it comes
#: back matters.
HEALTH_SHOT_WIDTH = 64
HEALTH_SHOT_QUALITY = 50
#: How long `sim_device health` waits for one reading of the screen before it says the screen cannot be read now: past
#: a real device's first, cold element tree (`connectors.iphone.wda_roles.COLD_SOURCE_TIMEOUT_S`), so a health check
#: made first thing is not cut short where an agent's snapshot would not be.
HEALTH_READ_S = 25.0
#: What `sim_device restart` says of a real device: what was started over is SimMirror's session, not the device.
NOT_RESTARTED = "the device itself was not restarted"
#: What `sim_device info` says before a real device's session is open: `boot` opens one, and powers nothing on.
NO_SESSION = "No session is open on the real device here; sim_device boot opens one (it does not power the device on)."
#: The states of a device whose state `sim_device info` reads.
READY_STATES = (READY, STALLED)
#: What `sim_device info` ends with: the version of SimMirror answering, which names its tools and what they take.
VERSION_LINE = f"sim-mirror {__version__}"


def device_line(instance: DeviceInstance) -> str:
    interface = instance.interface
    size = ""
    if interface is not None:
        # The interface's size, as snapshots measure it: an app turned to landscape is wider than it is tall.
        screen = interface.screen
        turned = f" {interface.words()}" if interface.turned else ""
        size = f" · {screen.width_pt}x{screen.height_pt}pt @{screen.scale:g}x{turned}"
    connected = f" · {instance.connection}" if instance.connection else ""
    # What it cannot do as it is reached, and what would let it -- the cable a real device lost, say, or what its
    # screen's helper said went wrong: else an agent refused a touch cannot tell the person why, or what to do.
    noted = instance.live_note
    note = f"\nnote: {noted}" if noted else ""
    return (
        f"{instance.name} · {instance.runtime} · {instance.state}{connected}{size}\n"
        f"udid {instance.udid}\n"
        f"{_built(instance)}{note}"
    )


def _built(instance: DeviceInstance) -> str:
    """How a build reaches the device: xcodebuild's destination, or Gradle's, which sim_build_run runs for it."""
    if instance.kind == "android":
        return "build with: sim_build_run (Gradle), which installs on this device"
    return f"build for: -destination '{build_destination(instance.udid)}'"


#: How `sim_device list` calls each kind of device.
KIND_WORDS = {"physical": "real device", "simulator": "simulator", "mac": "macOS app"}


def _kind_words(choice: DeviceChoice) -> str:
    if choice["kind"] == "android":
        return "Android emulator" if choice["connection"] is None else "Android phone"
    return KIND_WORDS[choice["kind"]]


def _agents_may_not_choose(udid: str, ctx: ToolContext) -> str | None:
    """Why an agent may not switch to this device; None when it may."""
    kind = kind_of(udid)
    if kind == "mac" and not ctx.config.mac_agents_choose:
        return "agents may not choose macOS apps here (mac.apps.agents_choose)"
    if kind == "physical" and not ctx.config.real_devices_agents_choose:
        return ctx.copy.agents_may_not_choose()
    if kind == "android" and udid.startswith(f"{PHONE_PREFIX}-") and not ctx.config.android_agents_choose:
        return ctx.copy.android_agents_may_not_choose()
    return None


def choice_line(choice: DeviceChoice, chosen: bool, last_error: str | None = None, who: tuple[str, ...] = ()) -> str:
    """One device an agent could switch to, as `sim_device list` shows it: with `who` else works on it, and what last
    kept what drives it from driving it, when something did."""
    real = choice["kind"] != "simulator"
    parts = [
        _kind_words(choice),
        choice["name"],
        choice["runtime"],
        choice["state"],
        *((choice["connection"],) if real and choice["connection"] else ()),
        *((choice["detail"],) if choice["detail"] else ()),
        f"udid {choice['udid']}",
        *(("in use here",) if chosen else ()),
        *who,
        *(() if choice["usable"] else ("cannot be used now",)),
        *((f"last error: {last_error}",) if last_error else ()),
    ]
    return " · ".join(parts)


async def _listing(ctx: ToolContext) -> Result:
    try:
        listed = await ctx.manager.devices(ctx.scope)
    except SimulatorUnavailable as exc:
        raise ToolRefused(str(exc), "unavailable") from exc
    running = ctx.instance()
    lines = [
        choice_line(
            choice,
            running is not None and choice["udid"] == running.udid,
            ctx.manager.last_error(choice["udid"]) if choice["kind"] != "simulator" else None,
            _who(ctx, choice["udid"], running),
        )
        for choice in listed
    ]
    lines += dict.fromkeys(why for choice in listed if (why := _agents_may_not_choose(choice["udid"], ctx)))
    default = ctx.manager.default_udid(ctx.scope)
    devices = [
        {
            **{key: value for key, value in choice.items() if key != "agents"},
            "in_use": running is not None and choice["udid"] == running.udid,
            "default": choice["udid"] == default,
            "used_by": [agent.title for agent in ctx.others_on(choice["udid"])],
            "may_choose": _agents_may_not_choose(choice["udid"], ctx) is None,
        }
        for choice in listed
    ]
    return answer(ctx, "\n".join(lines) or "No device is available here.", {"devices": devices})


def _who(ctx: ToolContext, udid: str, mine: DeviceInstance | None) -> tuple[str, ...]:
    """Who else a device in `sim_device list` is used by -- the other live agents working on it -- and whether it is
    the scope's own device, when it is not the agent's."""
    said = [f"used by {agent.title}, last call {ctx.selections_quiet(agent)} s ago" for agent in ctx.others_on(udid)]
    default = ctx.manager.default_udid(ctx.scope) if ctx.per_agent else None
    if default == udid and (mine is None or mine.udid != udid):
        said.append(f"the {ctx.copy.scope_noun}'s own device")
    return tuple(said)


async def _choose(args: dict[str, Any], ctx: ToolContext) -> Result:
    udid = args.get("udid")
    if not isinstance(udid, str) or not udid:
        raise ToolRefused("choose needs the udid of a device sim_device list shows")
    refused = _agents_may_not_choose(udid, ctx)
    if refused is not None:
        raise ToolRefused(refused, "not_allowed")
    if ctx.selections is not None and ctx.per_agent:
        return await _choose_own(udid, flag_arg(args.get("default"), "default"), ctx, ctx.selections)
    running = ctx.manager.instance(ctx.scope)
    # A device that failed is chosen again, which starts it afresh, rather than answered as in use.
    if running is not None and running.udid == udid and running.live:
        return _using(ctx, "already using " + device_line(running), running, switched=False)
    if running is not None and running.busy:
        raise ToolRefused(f"the device is busy: {running.busy}", "busy")
    try:
        # A device a build is running on keeps running until it is done, rather than being ended under it.
        await ctx.manager.choose(ctx.scope, udid, restarting=True, stop_old=not _building(ctx, running))
    except SimulatorUnavailable as exc:
        raise ToolRefused(str(exc), "unavailable") from exc
    instance = await ready_device(ctx)
    await ctx.actions.announced(instance, ctx.caller, "device", f"switched to {instance.name}", _nothing())
    return _using(ctx, "now using " + device_line(instance), instance, switched=True)


async def _choose_own(udid: str, default: bool, ctx: ToolContext, selections: Selections) -> Result:
    """Switch the calling agent to a device of its own. The scope's own device moves with it -- as every agent's did
    before -- while it is the only live agent here, or when it asks with `default`; the device it leaves is let go when
    nobody else works on it, nothing builds on it and it is not the scope's own."""
    mine = ctx.instance()
    # A device that failed is chosen again, which starts it afresh, rather than answered as in use.
    if mine is not None and mine.udid == udid and mine.live:
        return _using(ctx, "already using " + device_line(mine), mine, switched=False)
    if mine is not None and mine.busy:
        raise ToolRefused(f"the device is busy: {mine.busy}", "busy")
    alone = not selections.others(ctx.caller)
    try:
        if alone or default:
            current = ctx.manager.instance(ctx.scope)
            await ctx.manager.choose(ctx.scope, udid, restarting=True, stop_old=_unused(ctx, current), follow=False)
        else:
            await ctx.manager.vet(ctx.scope, udid)
    except SimulatorUnavailable as exc:
        raise ToolRefused(str(exc), "unavailable") from exc
    selections.bind(ctx.caller, udid, chosen=True)
    if mine is not None and mine.udid != ctx.manager.default_udid(ctx.scope) and _unused(ctx, mine):
        await ctx.manager.stop(ctx.scope, udid=mine.udid)
    instance = await ready_device(ctx)
    await ctx.actions.announced(instance, ctx.caller, "device", f"switched to {instance.name}", _nothing())
    said = "now using " + device_line(instance)
    if not alone:
        whose = (
            f"and the {ctx.copy.scope_noun}'s own device too" if default else "for you alone; other agents keep theirs"
        )
        said += f"\n{whose}"
    return _using(ctx, said, instance, switched=True)


def _using(ctx: ToolContext, said: str, instance: DeviceInstance, *, switched: bool) -> Result:
    """What a choice answers: the device the agent works on now, and whether it changed."""
    return answer(ctx, said, {"device": device_fields(instance), "switched": switched})


def _unused(ctx: ToolContext, instance: DeviceInstance | None) -> bool:
    """Whether a device the calling agent leaves may be let go: running, with no other live agent working on it,
    nothing building on it and nothing running on it."""
    if instance is None or not ctx.manager.is_current(instance) or instance.busy or ctx.others_on(instance.udid):
        return False
    return not _building(ctx, instance)


def _building(ctx: ToolContext, instance: DeviceInstance | None) -> bool:
    """Whether a build or a test run is under way on this device."""
    if instance is None or ctx.builds is None:
        return False
    return any(run.udid == instance.udid for run in ctx.builds.runs())


async def _nothing() -> None:
    return None


#: What a stop answers in fields: whether this agent let go of a device, which, and whether that was shut down too.
_STOPPED: dict[str, Any] = {"stopped": True, "udid": None, "shut_down": False}


async def _stop(args: dict[str, Any], ctx: ToolContext) -> Result:
    """End this scope's session on its device; with ``shutdown``, shut a simulator nobody else uses down too."""
    shutdown = flag_arg(args.get("shutdown"), "shutdown")
    running = ctx.instance()
    if running is None:
        return answer(ctx, await _nothing_to_stop(ctx, shutdown), _STOPPED | {"stopped": False})
    if running.busy:
        raise ToolRefused(f"the device is busy: {running.busy}", "busy")
    real = not ctx.manager.runs_here(running)
    others = ctx.others_on(running.udid)
    if others and ctx.selections is not None:
        # Theirs too: only this agent lets go of it.
        ctx.selections.unbind(ctx.caller)
        return answer(
            ctx,
            f"let go of {running.name}: {others[0].title} still works on it, so it keeps running. The next call that "
            "needs a device starts yours.",
            _STOPPED | {"udid": running.udid},
        )
    shared = bool(running.scopes - {ctx.scope.id})
    noun = {"android": "emulator", "mac": "app"}.get(running.kind, "simulator")
    off = shutdown and not real and not shared
    await ctx.manager.stop(ctx.scope, shutdown_device=off, udid=ctx.udid)
    if real:
        kept = "a real device is never shut down by SimMirror, so it stays on"
    elif shared:
        kept = f"another {ctx.copy.scope_noun} still uses it, so it keeps running"
    elif shutdown:
        kept = f"the {noun} is shut down"
    else:
        kept = f"the {noun} keeps running, and shutdown: true shuts it down too"
    said = f"stopped {running.name}: {kept}. The next call that needs the device starts it again."
    return answer(ctx, said, _STOPPED | {"udid": running.udid, "shut_down": off})


async def _nothing_to_stop(ctx: ToolContext, shutdown: bool) -> str:
    """What a stop with no session to end says: plainly that, and -- when the agent's device is still booted, as after
    its connection or SimMirror started again -- that it was not shut down, and how to shut it down. SimMirror shuts
    down only a device it runs a session on, since it cannot tell who else booted one it does not."""
    nothing = "Nothing is running here to stop; sim_device boot starts the device."
    udid = ctx.udid or ctx.manager.default_udid(ctx.scope)
    if udid is None:
        return nothing
    try:
        listed = await ctx.manager.devices(ctx.scope)
    except SimulatorUnavailable:
        return nothing
    found = next((choice for choice in listed if choice["udid"] == udid), None)
    if found is None or found["state"] != "Booted":
        return nothing
    said = (
        f"Nothing was stopped: SimMirror has no session on {found['name']} ({udid}) -- this connection is new, or "
        "SimMirror started again since it was used -- though it is still booted."
    )
    if not shutdown:
        return said
    return (
        f"{said} It was not shut down: SimMirror shuts down only a device it runs a session on. sim_device choose "
        f"with udid {udid}, then stop with shutdown: true, shuts it down."
    )


async def _restart(ctx: ToolContext) -> Result:
    running = ctx.instance()
    if running is not None and running.busy:
        raise ToolRefused(f"the device is busy: {running.busy}", "busy")
    real = (
        ctx.manager.kind(ctx.scope, ctx.udid) == "physical" if running is None else not ctx.manager.runs_here(running)
    )
    if real:
        return await _reconnect(ctx)
    # Measured: after an XCUITest run a device's apps stop answering accessibility, and only a restart of the
    # device brings them back -- not a reinstall, a relaunch or waiting.
    await ctx.manager.stop(ctx.scope, shutdown_device=True, restarting=True, udid=ctx.udid)
    again = await ready_device(ctx)
    return answer(ctx, "restarted · " + device_line(again), {"device": device_fields(again), "restarted": True})


async def _reconnect(ctx: ToolContext) -> Result:
    """A real device's restart: its session started over -- the screen, WebDriverAgent and the log attached again --
    and the device left as it is, since SimMirror never restarts or shuts down a real device. One that is not there
    any more is refused with why, and nothing is used in its place."""
    try:
        again = await ctx.manager.reconnect(ctx.scope, ctx.udid)
    except SimulatorUnavailable as exc:
        raise ToolRefused(f"could not reconnect to the device: {exc}", "unavailable") from exc
    instance = await ready_device(ctx)
    said = "reconnected: its session was started over" if again else "connected: a session was opened"
    whole = f"{said}, and {NOT_RESTARTED} · {device_line(instance)}"
    return answer(ctx, whole, {"device": device_fields(instance), "restarted": False})


async def _health(ctx: ToolContext) -> Result:
    """Whether the device can be seen, read and touched now, each asked of it, and what stands in the way -- one
    ``key: value`` line each, always the same keys in the same order."""
    instance = await ready_device(ctx)
    session = instance.session
    assert session is not None, "a ready device has a session"
    note = instance.live_note
    try:
        await session.screen.screenshot(max_width=HEALTH_SHOT_WIDTH, quality=HEALTH_SHOT_QUALITY)
        seen = "yes, live" if session.can(Capability.STREAM_H264) else "yes, by screenshot"
    except ConnectorError as exc:
        seen = f"no -- {exc}"
    read = await _reading(ctx, instance, session)
    if session.can(Capability.INPUT_TOUCH):
        silent = await session.answers() if session.answers is not None else None
        touched = "yes" if silent is None else f"no -- {silent}"
    elif instance.kind == "physical" and not ctx.config.wda_enabled:
        touched = f"no -- {ctx.copy.wda_off()}"
    else:
        touched = f"no -- {note}" if note else "no"
    whole = seen.startswith("yes") and read.startswith("yes") and touched == "yes"
    verdict = "ready to drive" if whole else "not ready to drive: tell the person what stands in the way"
    helper = session.last_error() if session.last_error is not None else None
    last = ctx.manager.last_error(instance.udid) or helper
    state = await gather(ctx.manager, ctx.actions, instance, look=False)
    said = (
        f"verdict: {verdict}\ndevice: {instance.name} · {instance.state}"
        f"{f' · {instance.connection}' if instance.connection else ''}\n"
        f"screen: {seen}\nreading: {read}\ntouch: {touched}\n"
        f"text_reader: {ctx.actions.pixels.state(ctx.config)}\n"
        f"note: {note or 'none'}\nlast_error: {last or 'none'}\n"
        f"state: {state.short()}"
    )
    fields = {
        "ready": whole,
        "device": device_fields(instance),
        "screen": {"ok": seen.startswith("yes"), "said": seen},
        "reading": {"ok": read.startswith("yes"), "said": read},
        "touch": {"ok": touched == "yes", "said": touched},
        "text_reader": ctx.actions.pixels.state(ctx.config),
        "last_error": last or None,
    }
    return answer(ctx, said, fields)


async def _reading(ctx: ToolContext, instance: DeviceInstance, session: DeviceSession) -> str:
    """How the device's screen is read, read once now within `HEALTH_READ_S`: its elements, only the text in its
    pixels, or not at all -- and why not, when the reading failed. A tree that cannot be read now -- one WebDriverAgent
    is still building -- with pixels that can is said as a snapshot would take it: read, from the pixels for now."""
    if session.reader is not None:
        failed = await _read_now(session.reader.accessibility())
        if failed is None:
            return f"yes, its elements ({instance.connector}), read now"
        pixels = await _read_pixels(ctx, instance, session)
        return f"no -- {failed}" if pixels is not None else f"yes, only the text in its pixels for now -- {failed}"
    pixels = await _read_pixels(ctx, instance, session)
    if pixels is None:
        return "only the text in its pixels, read now"
    return pixels if pixels == "no" else f"no -- {pixels}"


async def _read_pixels(ctx: ToolContext, instance: DeviceInstance, session: DeviceSession) -> str | None:
    """Read the text in the device's pixels once: None when it was, "no" when nothing reads them, else why not."""
    screen = instance.pictured or instance.screen
    assert screen is not None, "a ready device has a screen"
    pixels = ctx.actions.pixels.reader(instance.udid, session.screen, screen, ctx.config)
    return "no" if pixels is None else await _read_now(pixels.read())


async def _read_now(reading: Awaitable[object]) -> str | None:
    """Await one reading within `HEALTH_READ_S`: None when it answered, else why not."""
    try:
        await asyncio.wait_for(reading, HEALTH_READ_S)
    except (ConnectorError, DeviceControlError) as exc:
        return str(exc)
    except asyncio.TimeoutError:  # before Python 3.11, wait_for raises asyncio's own, not the builtin
        return f"it did not answer within {HEALTH_READ_S:g} seconds"
    return None


async def _rotate(args: dict[str, Any], ctx: ToolContext) -> Result:
    """Turn a simulator, and say how the app on screen then lies: one that does not turn that way stays as it was."""
    to = args.get("to")
    if to not in ROTATIONS:
        raise ToolRefused(f"rotate takes to: one of {', '.join(ROTATIONS)}")
    if ctx.manager.kind(ctx.scope, ctx.udid) == "physical":
        raise ToolRefused(
            "a real device is turned in the hand: sim_device rotate turns only a simulator", "unsupported"
        )
    instance = await ready_device(ctx)
    if Capability.ROTATE not in instance.capabilities:
        rebuild = (
            f"; the native helper here was built before it could, and `{ctx.copy.helper_build_command}` builds it again"
            if instance.connector == "native"
            else ", and only the native connector can"
        )
        raise ToolRefused(
            f"the {instance.connector} connector showing this device cannot turn it{rebuild}", "unsupported"
        )
    wanted: Orientation = "portrait_upside_down" if to == "upside_down" else to
    turned = await ctx.actions.rotate(instance, ctx.caller, wanted)
    if turned.orientation is None:
        unread = {"device": device_fields(instance), "asked": to, "lies": None, "turned": False}
        return answer(ctx, f"turned the device to {to}\n{turned.changes}", unread)
    lies = _ROTATION_NAMES.get(turned.orientation, turned.orientation)
    interface = instance.interface
    assert interface is not None, "a device read since turning has a screen"
    size = f"{interface.screen.width_pt}x{interface.screen.height_pt}pt"
    if turned.orientation == wanted:
        said = f"turned to {to}: the app on screen lies {lies} · {size}"
    else:
        said = (
            f"turned the device to {to}, but the app on screen stays {lies} · {size}: it does not turn that way "
            "(an app that runs only upright stays portrait, and an iPhone without a Home button is never upside "
            "down). The device stays turned, so an app that can turn will"
        )
    fields = {"device": device_fields(instance), "asked": to, "lies": lies, "turned": turned.orientation == wanted}
    return answer(ctx, f"{said}\n{turned.changes}", fields)


#: How `sim_device rotate` names the way an app lies: as its ``to`` takes it.
_ROTATION_NAMES = {"portrait_upside_down": "upside_down"}


async def _info(ctx: ToolContext) -> str:
    """The agent's device as it runs now, or why there is none -- then who is asking, and who else works on it."""
    said = await _device_info(ctx)
    if ctx.selections is None or not ctx.per_agent or not ctx.selections.others(ctx.caller):
        # Alone in its scope, an agent is told what it always was.
        return said
    mine = ctx.instance()
    udid = mine.udid if mine is not None else ctx.udid
    others = ctx.others_on(udid) if udid is not None else []
    lines = [said, f"agent: {ctx.caller.title}"]
    lines += [f"also working on it: {agent.title}, last call {ctx.selections_quiet(agent)} s ago" for agent in others]
    return "\n".join(lines)


async def _device_info(ctx: ToolContext) -> str:
    if await ctx.manager.gone(ctx.scope, ctx.udid):
        return SHUT_DOWN
    instance = ctx.instance()
    if instance is None:
        kind = ctx.manager.kind(ctx.scope, ctx.udid)
        if kind == "physical":
            return NO_SESSION
        if kind == "mac":
            return "No macOS app session is open here; sim_device boot starts it."
        if kind == "android":
            return "No Android device is running here; sim_device boot starts it."
        return "No simulator is running here; sim_device boot starts one."
    if instance.state not in READY_STATES:
        return device_line(instance)
    return f"{device_line(instance)}\nstate: {(await gather(ctx.manager, ctx.actions, instance, look=False)).short()}"


async def _state(args: dict[str, Any], ctx: ToolContext) -> Result:
    """How the device is now, each key on a line; with ``baseline``, saved as its baseline, or put back to it."""
    action = args.get("baseline")
    if action is not None and action not in BASELINE_ACTIONS:
        raise ToolRefused(f"baseline is one of {', '.join(BASELINE_ACTIONS)}")
    bundle = args.get("bundle_id")
    if bundle is not None and (not isinstance(bundle, str) or not bundle):
        raise ToolRefused("bundle_id is an app's id, like com.example.Notes")
    instance = await ready_device(ctx)
    baselines = ctx.baselines or Baselines()
    now = await gather(ctx.manager, ctx.actions, instance, (bundle,) if bundle else ())
    kept = baselines.get(instance.udid)
    if action == "save":
        baselines.save(instance.udid, now.baseline())
        # The agent that saved it knows the device matches it.
        baselines.told(ctx.caller, instance.udid)
        saved = ", ".join(key for key in BASELINE_KEYS if key in now.baseline())
        said = f"{now.text()}\nbaseline: saved ({saved}); each agent is told when the device no longer matches it"
        return answer(ctx, said, _state_fields(instance, now, now.baseline()) | {"saved": True})
    if action == "reset":
        if kept is None:
            raise ToolRefused(
                "this device has no baseline: sim_device state with baseline: save keeps one", "not_found"
            )
        if instance.busy:
            raise ToolRefused(f"the device is busy: {instance.busy}", "busy")
        done, left = await reset(ctx.manager, ctx.actions, instance, ctx.caller, kept, now)
        after = await gather(ctx.manager, ctx.actions, instance, (bundle,) if bundle else ())
        lines = [after.text(), f"baseline: put back {', '.join(done) or 'nothing: it already matched'}"]
        lines += [f"not put back: {item}" for item in left]
        fields = _state_fields(instance, after, kept) | {"put_back": list(done), "not_put_back": list(left)}
        return answer(ctx, "\n".join(lines), fields, error=bool(left))
    return answer(ctx, f"{now.text()}\nbaseline: {_compared(now, kept)}", _state_fields(instance, now, kept))


def _state_fields(instance: DeviceInstance, now: DeviceState, kept: dict[str, str] | None) -> dict[str, Any]:
    """The state for a script: every key's words, the baseline kept, and how the state differs from it."""
    return {
        "device": device_fields(instance),
        "state": dict(now.values),
        "baseline": kept,
        "drift": None if kept is None else now.drift(kept),
    }


def _compared(now: DeviceState, kept: dict[str, str] | None) -> str:
    """How the state compares with the device's baseline, in words."""
    if kept is None:
        return "none saved (baseline: save keeps this state as it)"
    drifted = now.drift(kept)
    if not drifted:
        return "matches the saved one"
    return f"differs -- {'; '.join(drifted)} (baseline: reset puts it back)"


#: What a location change leaves on the device, which its tool cannot read back: said by `sim_device state`.
_LOCATED = {"location": "set by SimMirror", "clear_location": None}


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    action = args.get("action", "info")
    if action in ("windows", "window"):
        instance = await ready_device(ctx)
        windows = instance.session.window_control if instance.session is not None else None
        if windows is None:
            raise ToolRefused("this device has no app window selection", "unsupported")
        if action == "window":
            target = args.get("window")
            if isinstance(target, bool) or not isinstance(target, (int, str)):
                raise ToolRefused("window needs a window ID or unique title")
            if instance.busy:
                raise ToolRefused(f"the device is busy: {instance.busy}", "busy")
            await windows.select_window(target)
            await ctx.manager.reconnect(ctx.scope, ctx.udid)
            said = "selected app window; take a new snapshot for fresh refs"
            return answer(ctx, said, {"device": device_fields(instance), "selected": target})
        info = await windows.windows()
        lines = [
            f"{w['id']}: {w['title']}" + (" (selected)" if w["id"] == info["window_id"] else "")
            for w in info["windows"]
        ]
        listed = [
            {"id": w["id"], "title": w["title"], "selected": w["id"] == info["window_id"]} for w in info["windows"]
        ]
        return answer(ctx, "\n".join(lines), {"device": device_fields(instance), "windows": listed})
    if action == "list":
        return await _listing(ctx)
    if action == "choose":
        return await _choose(args, ctx)
    if action == "stop":
        return await _stop(args, ctx)
    if action == "info":
        said = f"{await _info(ctx)}\n{VERSION_LINE}"
        mine = ctx.instance()
        return answer(ctx, said, {"version": __version__, "device": None if mine is None else device_fields(mine)})
    if action == "boot":
        instance = await ready_device(ctx)
        return answer(ctx, device_line(instance), {"device": device_fields(instance)})
    if action == "restart":
        return await _restart(ctx)
    if action == "rotate":
        return await _rotate(args, ctx)
    if action == "health":
        return await _health(ctx)
    if action == "state":
        return await _state(args, ctx)
    if action not in CHANGES:
        raise ToolRefused(f"action is one of {', '.join(DEVICE_ACTIONS)}")
    needs, change = CHANGES[action]
    instance = await ready_device(ctx)
    require(ctx, instance, (needs,), f"sim_device {action}")
    try:
        said, work = change(args, ctx.manager.changes(instance))
    except SettingRefused as exc:
        raise ToolRefused(str(exc)) from exc
    also = await ctx.actions.announced(instance, ctx.caller, "device", said, work)
    if action in _LOCATED:
        located = _LOCATED[action]
        if located is None:
            instance.overrides.pop("location", None)
        else:
            instance.overrides["location"] = f"{located}: {said}"
    fields = {"device": device_fields(instance), "changed": action, "did": said, "also": also or None}
    return answer(ctx, f"{said}\n{also}" if also else said, fields)


TOOL = make_tool("sim_device", (Capability.LIFECYCLE,), run)
