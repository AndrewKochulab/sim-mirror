# SPDX-License-Identifier: Apache-2.0
"""How a device must be before a walkthrough's first step, and how it gets back what it had.

A file says what it needs (`flows.model.Needs`): a clean app or a state that was kept, what the app may use, its
language and region, where the device is, its look and its text size, pictures, a push message. `DeviceConditions`
arranges it and puts it back when the walkthrough is over, however it ended. Its rules:

* **What it replaces is read and written down before anything is changed**, in a file for each device. A program that
  was killed in the middle puts it back when it next has that device. What cannot be read, so that nobody could put it
  back, is not changed.
* **What cannot be done here is said before anything is changed**, by `ConditionRefused`.
* **Newest first**, each by itself: one that cannot be put back is said and stays written down, the rest are put back.
* **What no tool can take back** -- pictures in a simulator's library, a message that arrived -- is done only when
  whoever plays the file said it may stay. A file may be somebody else's.
* **What an app wrote is set aside on the device and never deleted** (`platform.app_data`, `core.android_conditions`).

How each kind of device does it is its `ConditionTool`: `core.simulator_conditions` and `core.android_conditions`. A
real iPhone and a macOS app have none: they take a language as they start an app, and an iPhone its look and its place.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, TypeVar, runtime_checkable
from urllib.parse import quote, unquote

from sim_mirror.connectors.base import Capability
from sim_mirror.core.control import TEXT_SIZES, DeviceControl, ExactRestore
from sim_mirror.core.device_changes import EXACT, ChangeJournal, Left, put_back_one
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.flows.model import Needs
from sim_mirror.flows.schema import UNPROVED
from sim_mirror.platform.errors import DeviceControlError

logger = logging.getLogger(__name__)
T = TypeVar("T")

#: What is written down of an app's data once it is set aside, where nobody could tell later that it was.
ASIDE = "aside"
#: The states every app has without one being kept.
CLEAN, AS_IT_IS = "clean", "keep"
#: What a state that is kept may be named.
STATE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}\Z")
LANGUAGE = re.compile(r"\A[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*\Z")
REGION = re.compile(r"\A[A-Z]{2}\Z")
#: The most a push message may hold, in bytes: Apple's own limit.
PUSH_MAX = 4096
#: What a file's name ends with that holds a whole push message.
PUSH_FILES = (".json", ".apns")

#: Reads a file that a walkthrough names, by its name from the walkthrough's folder. OSError for one that may not be.
Beside = Callable[[str], bytes]


class ConditionRefused(Exception):
    """Something a walkthrough needs that this device, or this app, cannot be given. Nothing was changed for it."""


class Lost(ConditionRefused):
    """What cannot be put back, now or ever, since it is gone: said once, and not tried again."""


@runtime_checkable
class HasConditions(Protocol):
    """A device's control whose tool can do more than look and place."""

    def conditions(self) -> ConditionTool: ...


class ConditionTool(Protocol):
    """What one kind of device can be given beside its look and its place. Every `was` is plain JSON, and putting back
    what is back already, or what never was changed, does nothing."""

    def stays(self, udid: str) -> Mapping[str, str]:
        """What is only done when somebody said that it may stay, by its word, with why: no tool can take it back, or
        it can be lost for good meanwhile."""
        ...

    #: What it has no way to do, with why.
    cannot: Mapping[str, str]

    def service(self, name: str) -> object:
        """A permission by its name in a file. Raises `ConditionRefused` for one nobody can answer here."""
        ...

    async def data_was(self, udid: str, app: str, state: str) -> Any:
        """What there is to set aside of an app's own; `state` is the one it is to have, empty for none."""
        ...

    async def set_data(self, udid: str, app: str, state: str, was: Any) -> None:
        """Set aside what a closed app wrote, and give it the state's."""
        ...

    async def data_back(self, udid: str, app: str, was: Any, *, late: bool) -> None:
        """Give a closed app back what it had. What it wrote since is deleted, or kept beside when it comes back `late`:
        somebody may have used the app after the walkthrough's program was gone."""
        ...

    async def keep_data(self, udid: str, app: str, state: str) -> None:
        """Keep what a closed app wrote under a name, on this device."""
        ...

    async def permissions_was(self, udid: str, app: str, wanted: Mapping[str, str], *, clean: bool) -> Any:
        """What an app was answered, for those wanted -- and all others too when it is to be `clean`."""
        ...

    async def set_permissions(self, udid: str, app: str, wanted: Mapping[str, str], was: Any) -> None:
        """Have the app ask again for all that is in `was`, and answer those wanted: ``allow`` or ``refuse``."""
        ...

    async def permissions_back(self, udid: str, app: str, was: Any) -> None: ...

    async def region_language(self, udid: str, app: str) -> str:
        """The language an app has now, to say a region with; empty when nobody can tell."""
        ...

    async def locale_was(self, udid: str, app: str) -> Any:
        """The language an app was given, or None where it is given one only as it is started."""
        ...

    async def set_locale(self, udid: str, app: str, language: str, region: str) -> None: ...

    async def locale_back(self, udid: str, app: str, was: Any) -> None: ...

    async def photos_was(self, udid: str) -> Any: ...

    async def set_photos(self, udid: str, pictures: Sequence[tuple[str, bytes]], was: Any) -> None: ...

    async def photos_back(self, udid: str, was: Any) -> None: ...

    async def push(self, udid: str, app: str, payload: bytes) -> None: ...


def launch_arguments(language: str, region: str) -> list[str]:
    """What an iPhone's or a Mac's app is started with to speak a language, as Xcode does: for this start only, and
    the device keeps its own."""
    given: list[str] = []
    if language:
        given += ["-AppleLanguages", f"({language})"]
    if language and region:
        parts = language.split("-")
        # A script stays (zh-Hant), the region of the language goes: pt-BR in Portugal is pt_PT.
        script = [part for part in parts[1:] if len(part) == 4]
        given += ["-AppleLocale", "-".join([parts[0], *script]) + f"_{region}"]
    return given


def message(push: str, beside: Beside | None) -> bytes:
    """The push message a file means: the words themselves, or a file beside it with all of one."""
    if not push.endswith(PUSH_FILES):
        found: Any = {"aps": {"alert": push, "sound": "default"}}
    else:
        try:
            found = json.loads(_read(push, beside))
        except (ValueError, RecursionError) as error:
            raise ConditionRefused(f"push: {push} is not JSON: {error}") from error
        if not isinstance(found, dict) or not isinstance(found.get("aps"), dict):
            raise ConditionRefused(f"push: {push} is no push message: it has no “aps”")
    payload = json.dumps(found, ensure_ascii=False).encode()
    if len(payload) > PUSH_MAX:
        raise ConditionRefused(f"push: a message may hold {PUSH_MAX:,} bytes, and this one has {len(payload):,}")
    return payload


def _read(name: str, beside: Beside | None) -> bytes:
    if beside is None:
        raise ConditionRefused(f"{name} cannot be read: nobody said where the walkthrough's files are")
    try:
        return beside(name)
    except OSError as error:
        raise ConditionRefused(f"{name} cannot be read: {error}") from error


@dataclass
class Arranged:
    """What a walkthrough's app is started with, and what is done once it runs."""

    launch: list[str] = field(default_factory=list)
    #: Has the push message arrive.
    then: Callable[[], Awaitable[None]] | None = None


@dataclass
class _Plan:
    """What a file needs, read whole and found possible before anything is changed."""

    state: str = ""
    permissions: Mapping[str, str] = field(default_factory=dict)
    launch: list[str] = field(default_factory=list)
    #: The language and the region a tool gives an app.
    locale: tuple[str, str] | None = None
    place: tuple[float, float] | None = None
    appearance: str = ""
    text_size: str = ""
    pictures: list[tuple[str, bytes]] = field(default_factory=list)
    push: bytes | None = None


class DeviceConditions:
    """Arranges what walkthroughs need on the devices of one manager, and puts it back.

    `folder` is where what each device had is written down, a file for each; without one it is only kept in memory."""

    def __init__(self, folder: Path | None = None) -> None:
        self._folder = folder
        self._journals: dict[str, ChangeJournal] = {}
        #: What is being changed now, by device: finished before anything is put back, also when whoever asked gave up.
        self._doing: dict[str, asyncio.Future[Any]] = {}
        #: What was changed by this program and is put back for the first time, by device: all else comes back late.
        self._ours: dict[str, set[str]] = {}
        #: What was put back and could not be crossed out, such as on a full disk, by device.
        self._done: dict[str, set[str]] = {}

    # -- what is written down ----------------------------------------------------------------------------------------

    def _journal(self, udid: str) -> ChangeJournal:
        if udid not in self._journals:
            path = None if self._folder is None else self._folder / f"{quote(udid, safe='')}.json"
            self._journals[udid] = ChangeJournal(path)
        return self._journals[udid]

    def left(self, udid: str) -> dict[str, Any]:
        """What a device has not been given back yet, oldest first."""
        found = self._journal(udid).pending().get(udid)
        done = self._done.get(udid, ())
        return {what: was for what, was in found.changes.items() if what not in done} if found is not None else {}

    def waiting(self) -> list[str]:
        """The devices that something is written down for, by an earlier program too."""
        written = [] if self._folder is None else [unquote(path.stem) for path in sorted(self._folder.glob("*.json"))]
        return [udid for udid in dict.fromkeys([*written, *self._journals]) if self.left(udid)]

    def _write(self, instance: DeviceInstance, changes: Mapping[str, Any]) -> None:
        self._journal(instance.udid).write(instance.udid, Left(instance.developer_dir, dict(changes)))

    async def _whole(self, udid: str, work: Awaitable[T]) -> T:
        """Do it to its end, also when whoever asked is gone meanwhile."""
        doing = self._doing[udid] = asyncio.ensure_future(work)
        return await asyncio.shield(doing)

    # -- before the first step ---------------------------------------------------------------------------------------

    async def arrange(
        self,
        instance: DeviceInstance,
        control: DeviceControl,
        needs: Needs,
        app: str,
        *,
        beside: Beside | None = None,
        may_stay: bool = False,
        had_photos: bool = False,
    ) -> Arranged:
        """Bring the device to where the walkthrough begins. The app is closed, if anything of it is changed: start it
        with what this answers, and then have the rest done.

        `beside` reads the files the walkthrough names. `may_stay` says that what no tool can take back may be done.
        `had_photos` says that the pictures were put in for an earlier try and are there still. Raises
        `ConditionRefused` before anything was changed, and DeviceControlError when the device's tool failed: `put_back`
        is for whoever called, in every case."""
        plan = await self._planned(instance, control, needs, app, beside, may_stay)
        udid = instance.udid
        #: What is changed, what it replaces, and how: all of it read before the first of it is done.
        changes: list[tuple[str, Any, Callable[[], Awaitable[None]]]] = []
        arranged = Arranged(plan.launch)
        tool = control.conditions() if isinstance(control, HasConditions) else None
        if tool is not None:
            clean = plan.state == CLEAN
            if plan.state:
                state = "" if clean else plan.state
                data = await tool.data_was(udid, app, state)
                changes.append((f"data {app}", data, lambda: tool.set_data(udid, app, state, data)))
            if plan.permissions or clean:
                asked = await tool.permissions_was(udid, app, plan.permissions, clean=clean)
                changes.append(
                    (f"permissions {app}", asked, lambda: tool.set_permissions(udid, app, plan.permissions, asked))
                )
            if plan.locale is not None:
                language, region = plan.locale
                spoken = await tool.locale_was(udid, app)
                changes.append((f"locale {app}", spoken, lambda: tool.set_locale(udid, app, language, region)))
            if plan.pictures and not ("photos" in tool.stays(udid) and had_photos):
                shown = await tool.photos_was(udid)
                changes.append((f"photos {shown}", shown, lambda: tool.set_photos(udid, plan.pictures, shown)))
            if plan.push is not None:
                push = plan.push
                arranged.then = lambda: tool.push(udid, app, push)
        if plan.appearance:
            look = await _looked(control, udid, "appearance")
            changes.append(("appearance", look, lambda: control.appearance(udid, plan.appearance)))
        if plan.text_size:
            size = await _looked(control, udid, "text_size")
            changes.append(("text_size", size, lambda: control.text_size(udid, plan.text_size)))
        if plan.place is not None:
            place = plan.place
            before = list(instance.changes.place) if instance.changes.place else True
            changes.append(("location", before, lambda: control.locate(udid, *place)))
        if tool is not None and (plan.state or plan.permissions or plan.locale):
            await control.terminate(udid, app)
        for what, was, change in changes:
            await self._change(instance, what, was, change)
        return arranged

    async def _change(
        self, instance: DeviceInstance, what: str, was: Any, change: Callable[[], Awaitable[None]]
    ) -> None:
        """One change, what it replaces written down first: None is nothing that could be put back."""
        if was is None:
            await self._whole(instance.udid, change())
            return
        udid = instance.udid
        changes = self.left(udid)
        # What an earlier change of the kind replaced is what the device had. Last again, as the newest goes first.
        first = _both(what, changes.pop(what, None), was)
        self._write(instance, {**changes, what: first})
        self._done.pop(udid, None)

        async def changed() -> None:
            await change()
            # Only now is what comes later the walkthrough's. Until here it may be a person's.
            self._ours.setdefault(udid, set()).add(what)
            if isinstance(first, dict) and ASIDE in first:
                self._write(instance, {**changes, what: {**first, ASIDE: True}})

        await self._whole(udid, changed())

    async def _planned(
        self,
        instance: DeviceInstance,
        control: DeviceControl,
        needs: Needs,
        app: str,
        beside: Beside | None,
        may_stay: bool,
    ) -> _Plan:
        tool = control.conditions() if isinstance(control, HasConditions) else None
        plan = _Plan(state="" if needs.state == AS_IT_IS else needs.state, permissions=needs.permissions)
        if needs.network:
            raise ConditionRefused(f"network: {UNPROVED['network']}")
        named = {
            "state": plan.state, "permissions": plan.permissions, "language": needs.language, "region": needs.region,
            "push": needs.push,
        }  # fmt: skip
        for word, value in named.items():
            if value and not app:
                raise ConditionRefused(f"{word}: it is an app's, and the file names none")
        for word, value in {**named, "photos": needs.photos}.items():
            if value and tool is None and word not in ("language", "region"):
                raise ConditionRefused(f"{word}: no tool can do that on {_KINDS[instance.kind]}")
            if value and tool is not None and word in tool.cannot:
                raise ConditionRefused(f"{word}: {tool.cannot[word]}")
            if value and tool is not None and word in tool.stays(instance.udid) and not may_stay:
                raise ConditionRefused(f"{word}: {tool.stays(instance.udid)[word]}")
        if plan.state and plan.state != CLEAN and not STATE.match(plan.state):
            raise ConditionRefused(f"state: “{plan.state}” is no name of a state")
        if tool is not None:
            for name in needs.permissions:
                tool.service(name)
        if needs.language or needs.region:
            await self._speaks(plan, instance, tool, needs, app)
        for word, value, takes in (
            ("place", needs.place, Capability.LOCATION),
            ("appearance", needs.appearance, Capability.APPEARANCE),
            ("text_size", needs.text_size, Capability.ACCESSIBILITY),
        ):
            if value and takes not in instance.capabilities:
                raise ConditionRefused(
                    f"{word}: the {instance.connector} connector showing this device cannot change it"
                )
        if needs.text_size and needs.text_size not in TEXT_SIZES:
            raise ConditionRefused(f"text_size: “{needs.text_size}” is not one of {', '.join(TEXT_SIZES)}")
        plan.appearance, plan.text_size = needs.appearance, needs.text_size
        if needs.place:
            if instance.changes.place == ():
                raise ConditionRefused("place: the device is moving along a route, which nobody could put back")
            latitude, _, longitude = needs.place.partition(",")
            plan.place = float(latitude), float(longitude)
        plan.pictures = [(name, _read(name, beside)) for name in needs.photos]
        plan.push = message(needs.push, beside) if needs.push else None
        return plan

    @staticmethod
    async def _speaks(
        plan: _Plan, instance: DeviceInstance, tool: ConditionTool | None, needs: Needs, app: str
    ) -> None:
        """The language an app is to speak: said as it is started, or given to it by the device's tool."""
        language, region = needs.language, needs.region
        if (language and not LANGUAGE.match(language)) or (region and not REGION.match(region)):
            raise ConditionRefused(f"language: “{language or region}” is none")
        if not language and tool is not None:
            language = await tool.region_language(instance.udid, app)
        if not language:
            raise ConditionRefused("region: say the language beside it, since nobody can tell which the app has")
        if instance.kind == "android":
            plan.locale = language, region
            return
        plan.launch = launch_arguments(language, region)
        if not needs.language:
            # The languages stay the person's own list; only how dates and numbers are written changes.
            plan.launch = plan.launch[2:]

    # -- afterwards --------------------------------------------------------------------------------------------------

    async def put_back(self, instance: DeviceInstance, control: DeviceControl) -> list[str]:
        """Give the device back what it had, newest first. Answers what could not be, which stays written down."""
        return await self.put_back_on(control, instance.udid)

    async def put_back_on(self, control: DeviceControl, udid: str) -> list[str]:
        doing = self._doing.pop(udid, None)
        if doing is not None and not doing.done():
            await asyncio.wait([doing])
            if not doing.cancelled():
                doing.exception()  # Whoever asked for it is gone.
        if not self.left(udid):
            return []
        return await self._whole(udid, self._all_back(control, udid))

    async def _all_back(self, control: DeviceControl, udid: str) -> list[str]:
        journal = self._journal(udid)
        pending = journal.pending()[udid]
        left = self.left(udid)
        failed: list[str] = []
        ours = self._ours.pop(udid, set())
        for what, was in reversed(list(left.items())):
            try:
                await _one_back(control, udid, what, was, late=what not in ours)
            except (DeviceControlError, ConditionRefused, OSError, ValueError) as error:
                logger.warning("could not put back the %s of %s: %s", what, udid, error)
                failed.append(what)
                if not isinstance(error, Lost):
                    continue
            del left[what]
            try:
                journal.write(udid, Left(pending.developer_dir, left))
                self._done.pop(udid, None)
            except OSError as error:
                # The device has it all the same, and so shall the rest.
                logger.warning("could not write down that %s has its %s back: %s", udid, what, error)
                self._done.setdefault(udid, set()).add(what)
        return failed

    def developer_dir(self, udid: str) -> str:
        """The Xcode what was written down for a device was changed with."""
        found = self._journal(udid).pending().get(udid)
        return found.developer_dir if found is not None else ""

    # -- states ------------------------------------------------------------------------------------------------------

    async def keep_state(self, instance: DeviceInstance, control: DeviceControl, app: str, name: str) -> None:
        """Close an app and keep what it wrote under a name, on this device, for files that need that state."""
        if not isinstance(control, HasConditions):
            raise ConditionRefused(f"state: no tool can keep one on {_KINDS[instance.kind]}")
        if not STATE.match(name) or name in (CLEAN, AS_IT_IS):
            raise ConditionRefused(f"state: “{name}” cannot be the name of a state")
        await control.terminate(instance.udid, app)
        await self._whole(instance.udid, control.conditions().keep_data(instance.udid, app, name))


def _both(what: str, first: Any, now: Any) -> Any:
    """What the device had before two changes of a kind, the first of which was not put back yet."""
    if first is None:
        return now
    if what.startswith("data ") and isinstance(first, list):
        return [*first, *(folder for folder in now if folder not in first)]
    if what.startswith("permissions "):
        return {**now, **first}
    return first


_KINDS = {
    "simulator": "a simulator",
    "physical": "a real iPhone or iPad",
    "android": "an Android device",
    "mac": "a macOS app",
}


async def _looked(control: DeviceControl, udid: str, what: str) -> Any:
    """How a device looks now, to be put back."""
    if isinstance(control, ExactRestore):
        return {EXACT: await control.saved(udid, what)}
    now = getattr(await control.display(udid), what)
    if now is None:
        raise ConditionRefused(f"{what}: nobody can tell what it is now, so nobody could put it back")
    return now


async def _one_back(control: DeviceControl, udid: str, what: str, was: Any, *, late: bool) -> None:
    kind, _, app = what.partition(" ")
    if kind == "location" and isinstance(was, list):
        await control.locate(udid, float(was[0]), float(was[1]))
        return
    if kind in ("appearance", "text_size", "location"):
        await put_back_one(control, udid, kind, was)
        return
    if not isinstance(control, HasConditions):
        raise ConditionRefused(f"this device has no tool for {what}")
    tool = control.conditions()
    if kind == "data":
        await control.terminate(udid, app)
        await tool.data_back(udid, app, was, late=late)
    elif kind == "permissions":
        await tool.permissions_back(udid, app, was)
    elif kind == "locale":
        await tool.locale_back(udid, app, was)
    elif kind == "photos":
        await tool.photos_back(udid, was)
    else:
        raise ConditionRefused(f"nobody knows how to put back {what}")
