# SPDX-License-Identifier: Apache-2.0
"""One agent drives a device at a time.

Two agents' taps interleaved on one phone spoil both their runs, and neither can tell. So each device remembers its
driver (`instance.Driver`): the agent whose call last changed it -- `sim_act`; `sim_app` launching, quitting or
installing an app or opening a URL; `sim_build_run` and `sim_test`; `sim_record` starting or stopping a recording;
and `sim_device` choosing, booting, restarting, stopping, turning or setting the device (`CHANGING`). Looking never
does: a snapshot, a screenshot, `sim_device info`, `list` and `health` are answered whoever drives.

While a call of the driver's is under way, or it has acted within `HOLD_S`, another agent's call that would change the
device is refused with who holds it and since when (`HostCopy.device_held`), where ``device.exclusive`` says so -- on
every device by default -- unless the call says ``steal: true``, which takes it over. After `HOLD_S` with no call from
its driver the device passes over by itself, saying nothing; and at once when the driver's connection ends -- its token
revoked as the agent's MCP server closes -- so an agent started again is not kept off its own device. Where it is not
refused -- ``device.exclusive`` off, a simulator under ``real_devices``, or a call that steals -- the answer starts by
saying another agent also drove the device, and how long ago (`HostCopy.also_drove`). The runtime also refuses a call
on a device another live agent works on (`core.selections`), before the call runs.

One long piece of work that has a device to itself (`Driver.sole`), a walkthrough, keeps it whatever
``device.exclusive`` says: until it ends, an agent steals it, or a person touches it (`DeviceInstance.touched`).
"""

from __future__ import annotations

import time
import weakref
from collections.abc import Callable, Iterable

from sim_mirror.core.instance import DeviceInstance, Driver
from sim_mirror.core.lanes import of_connection
from sim_mirror.host_copy import HostCopy
from sim_mirror.protocol import notice
from sim_mirror.reasons import about
from sim_mirror.seams import Caller

#: How long after its last call a driver holds a device.
HOLD_S = 120.0
#: How seldom who watches a device is told that one agent waits for another there.
TELL_EVERY_S = 60.0
#: The tools that change a device, and -- where only some of a tool's actions do -- those actions.
CHANGING: dict[str, frozenset[str] | None] = {
    "sim_act": None,
    # Its steps change the device; measuring alone does not, but it is held as one call either way.
    "sim_motion": None,
    # Every cell changes the device's settings, and its steps the screen.
    "sim_matrix": None,
    "sim_app": frozenset({"launch", "terminate", "install", "open_url"}),
    "sim_build_run": None,
    "sim_test": None,
    "sim_record": frozenset({"start", "stop"}),
    "sim_device": frozenset(
        {
            "choose",
            "boot",
            "restart",
            "stop",
            "appearance",
            "status_bar",
            "location",
            "clear_location",
            "text_size",
            "contrast",
            "reduce_motion",
            "rotate",
        }
    ),
}


def changes_device(name: object, arguments: object) -> bool:
    """Whether a call to this tool with these arguments changes the device, rather than only reading it."""
    if name == "sim_screenshot":
        # A screenshot only looks, unless it holds a finger down for a pressed state (`core.pressed`).
        return isinstance(arguments, dict) and arguments.get("press") is not None
    if not isinstance(name, str) or name not in CHANGING:
        return False
    actions = CHANGING[name]
    return isinstance(arguments, dict) and (actions is None or arguments.get("action") in actions)


class Held(Exception):
    """A call refused because another agent drives the device; its message says who, and how to take it."""


def exclusive(mode: str, *, real: bool) -> bool:
    """Whether ``device.exclusive`` set to `mode` lets one agent at a time drive a device: a real one, or one on this
    Mac -- a simulator, an emulator."""
    return mode == "all" or (mode == "real_devices" and real)


class Drivers:
    """Who drives each device, on the runtime's clock -- and this Mac's time of day, said in a refusal."""

    def __init__(
        self,
        copy: HostCopy | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self._copy = copy or HostCopy()
        self._clock = clock
        self._wall = wall
        #: The device each agent last drove, by its key.
        self._drove: weakref.WeakValueDictionary[str, DeviceInstance] = weakref.WeakValueDictionary()
        #: When a device's viewers were last told that an agent waits for it, by its key and the holder's.
        self._told: dict[tuple[str, str], float] = {}

    def holder(self, caller: Caller, instance: DeviceInstance) -> Driver | None:
        """Another agent that holds the device now: a call of its under way, or one within `HOLD_S`; else None."""
        driver = instance.driver
        if driver is None or driver.key == caller.key:
            return None
        return driver if driver.calls > 0 or self._clock() - driver.last_call < HOLD_S else None

    def held(self, holder: Driver, instance: DeviceInstance) -> Held:
        """The refusal of a call on a device another agent holds: who, since when, and how to take it."""
        if holder.person:
            return Held(self._copy.person_checks(instance.name))
        since = time.strftime("%H:%M:%S", time.localtime(holder.since_wall))
        if holder.sole:
            return Held(self._copy.plays_there(instance.name, holder.title, since))
        quiet = round(self._clock() - holder.last_call)
        said = self._copy.device_held(instance.name, holder.title, since, quiet)
        free = None if holder.calls > 0 else HOLD_S - (self._clock() - holder.last_call)
        return Held(f"{said} {self.free(free, HOLD_S)}")

    def free(self, in_s: float | None, after_s: float) -> str:
        """When a held device is free: at a time of day `in_s` from now, or -- None, a call of the holder's under way
        -- `after_s` after that call ends."""
        if in_s is None:
            return self._copy.free_after_call(round(after_s))
        return self._copy.free_at(time.strftime("%H:%M:%S", time.localtime(self._wall() + max(0.0, in_s))))

    def drives(self, caller: Caller, instance: DeviceInstance) -> bool:
        """Whether this agent holds the device now: a call of its under way, or one within `HOLD_S`."""
        driver = instance.driver
        if driver is None or driver.key != caller.key:
            return False
        return driver.calls > 0 or self._clock() - driver.last_call < HOLD_S

    def take(
        self, caller: Caller, instance: DeviceInstance, *, exclusive: bool, steal: bool, sole: bool = False
    ) -> str:
        """Let this agent's call drive the device, answering what it should be told -- another agent also drove it
        lately -- or "". Raises `Held` when another agent holds it, `exclusive` is on and the call does not steal, and
        whenever a person's check holds it. With `sole` it is one long piece of work that keeps the device to itself:
        from this agent's other calls too, and from other agents' also where `exclusive` is off.
        Each call taken is ended with `done`, and `sole` work with `release`."""
        now = self._clock()
        driver = instance.driver
        mine = driver is not None and driver.key == caller.key
        if driver is not None and mine and driver.sole and not steal:
            raise Held(self._copy.plays_already(instance.name))
        if driver is not None and mine and not driver.sole and not sole:
            driver.last_call = now
            driver.calls += 1
            return ""
        note = ""
        holder = self.holder(caller, instance)
        if holder is not None:
            if holder.person or ((exclusive or holder.sole) and not steal):
                self._tell_waits(caller, holder, instance)
                raise self.held(holder, instance)
            note = self._copy.also_drove(holder.title, round(now - holder.last_call))
        instance.driver = Driver(
            caller.scope.id, caller.key, caller.title, now, self._wall(), now, 1, person=caller.person, sole=sole
        )
        self._tell_moved(caller, instance)
        return note

    def _tell_waits(self, caller: Caller, holder: Driver, instance: DeviceInstance) -> None:
        """Tell who watches a device that another agent wants it: once per two of them in `TELL_EVERY_S`. A person who
        asks is told by the answer, and one whose check runs knows it."""
        if caller.person or holder.person:
            return
        pair, now = (caller.key, holder.key), self._clock()
        if now - self._told.get(pair, float("-inf")) < TELL_EVERY_S:
            return
        self._told = {told: at for told, at in self._told.items() if now - at < TELL_EVERY_S} | {pair: now}
        said = f"{caller.title} wants this device too, and {holder.title} works on it."
        instance.events.publish(notice("agent_waits", said, about(agent=holder.title, other=caller.title)))

    def _tell_moved(self, caller: Caller, instance: DeviceInstance) -> None:
        """Tell who watches the device an agent worked on until now that it works on this one."""
        if caller.person:
            return
        left = self._drove.get(caller.key)
        self._drove[caller.key] = instance
        if left is None or left is instance or left.driver is None or left.driver.key != caller.key:
            return
        said = f"{caller.title} works on {instance.name} now."
        moved = about(agent=caller.title, device=instance.name, udid=instance.udid)
        left.events.publish(notice("agent_moved", said, moved))

    def done(self, caller: Caller, instance: DeviceInstance) -> None:
        """A call that changed the device has ended: its last call is now, and the device is held `HOLD_S` from here
        -- however long the call ran, it was held all along. A device this agent's call brought up is driven by it; one
        another agent took meanwhile stays theirs, and `sole` work of this agent's own that began meanwhile goes on."""
        driver = instance.driver
        if driver is None:
            now = self._clock()
            instance.driver = Driver(caller.scope.id, caller.key, caller.title, now, self._wall(), now)
        elif driver.key == caller.key and not driver.sole:
            driver.last_call = self._clock()
            driver.calls = max(0, driver.calls - 1)

    @staticmethod
    def release(hold: Driver | None, instances: Iterable[DeviceInstance]) -> None:
        """`sole` work has ended: whichever device it still holds passes over at once, also where the scope it was begun
        for has let go of the device meanwhile. One that was taken from it stays the other's."""
        for instance in instances:
            if hold is not None and instance.driver is hold:
                instance.driver = None

    @staticmethod
    def let_go(key: str, instances: Iterable[DeviceInstance]) -> list[str]:
        """The devices an agent's connection drove -- its own agent, or any lane of it (`core.lanes`) -- let go now that
        connection has ended: their udids."""
        held = [
            instance
            for instance in instances
            if instance.driver is not None and of_connection(instance.driver.key, key)
        ]
        for instance in held:
            instance.driver = None
        return [instance.udid for instance in held]
