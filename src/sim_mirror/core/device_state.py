# SPDX-License-Identifier: Apache-2.0
"""What a device is like now, a baseline to hold it to, and putting it back to that baseline.

A device outlives the session that last used it: one agent leaves an iPad turned landscape, its text at the largest
size, a demo status bar on, a permission prompt waiting -- and the next finds it so with nothing saying it was. `gather`
reads the device's state as its tools can say it, each key always there and in the same order (`STATE_KEYS`): how the
app on screen lies, how the device looks, its status bar and location as SimMirror set them, the app in front and the
apps running, the permissions they were answered, which way touches reach it, and a system dialog in front. What
cannot be read is said so, with why, rather than guessed.

A **baseline** is the part of that state a person expects a device to keep between sessions (`BASELINE_KEYS`), saved
by an agent (``sim_device state`` with ``baseline: "save"``), per device (`Baselines`). Each agent is told once, at its
first call on a device that has one, when the device no longer matches it (`Baselines.drift_note`); ``baseline:
"reset"`` puts back what it can (`reset`) through the device's change ledger, so a real device still gets back what it
had when it is let go.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sim_mirror.connectors.base import Capability
from sim_mirror.core.actions import ActionError, AgentActions
from sim_mirror.core.control import DisplayState, ProbedState, StateProbe
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.manager import DeviceManager
from sim_mirror.perception.model import ScreenTree
from sim_mirror.perception.system_alert import MOST_ELEMENTS
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.seams import Caller
from sim_mirror.storage.private import ensure_private_dir

logger = logging.getLogger(__name__)

#: Every key of a device's state, in the order it is said.
STATE_KEYS = (
    "orientation",
    "appearance",
    "text_size",
    "contrast",
    "reduce_motion",
    "status_bar",
    "location",
    "front_app",
    "running",
    "permissions",
    "input_path",
    "system_alert",
)
#: What a baseline keeps, and a reset puts back: what a person sets and expects to find as they left it.
BASELINE_KEYS = ("orientation", "appearance", "text_size", "contrast", "reduce_motion", "status_bar", "location")
#: The keys `DeviceState.short` says, for `sim_device info` and `health`.
SHORT_KEYS = ("orientation", "appearance", "text_size", "status_bar", "system_alert")
#: The word for a key whose value could not be read; the reason follows it.
UNKNOWN = "unknown"
#: What a location SimMirror did not set reads as: simctl, devicectl and the emulator cannot say where a device is.
NO_LOCATION = "none set by SimMirror (one set elsewhere cannot be read)"
#: What a status bar reads as when the device's tool cannot say and SimMirror changed nothing.
OWN_STATUS_BAR = "the device's own"
#: What the app in front reads as when the screen's elements belong to no app: the home screen's, or the system's.
HOME_SCREEN = "none: the home screen, or the system, is in front"
#: What a system alert's root holds: its title and message, a field, and its buttons.
ALERT_ROLES = frozenset({"StaticText", "Button", "TextField", "SecureTextField"})
#: The most running apps whose names are read to find the one in front by its name.
FRONT_CANDIDATES = 8
#: The most running apps listed.
RUNNING_MAX = 8
#: How the ways an interface lies are named: as `sim_device rotate` takes them.
ORIENTATION_NAMES = {"portrait_upside_down": "upside_down"}
#: What a value read earlier than now says after it.
LAST_READ = "(as last read"
#: Where each device's baseline is kept, in the state store's run folder.
BASELINES_FILE = "baselines.json"


@dataclass(frozen=True)
class DeviceState:
    """A device's state, one value in words for each of `STATE_KEYS`."""

    values: Mapping[str, str]

    def text(self) -> str:
        """Every key as a ``key: value`` line, in `STATE_KEYS` order."""
        return "\n".join(f"{key}: {self.values.get(key, UNKNOWN)}" for key in STATE_KEYS)

    def short(self) -> str:
        """The keys a person notices first, on one line -- those that were read, and those that cannot be left out:
        how the app lies."""
        shown = [
            (key, value)
            for key in SHORT_KEYS
            if not (value := self.values.get(key, UNKNOWN)).startswith(UNKNOWN) or key == "orientation"
        ]
        return " · ".join(f"{key} {value}" for key, value in shown) + " (sim_device state says more)"

    def baseline(self) -> dict[str, str]:
        """What a baseline keeps of this state: the `BASELINE_KEYS` whose values were read."""
        return {key: value for key in BASELINE_KEYS if _read_now(value := self.values.get(key, UNKNOWN))}

    def drift(self, baseline: Mapping[str, str]) -> list[str]:
        """How this state differs from `baseline`, one ``key: was X, now Y`` each; a key either cannot say is left
        out."""
        drifted: list[str] = []
        for key in BASELINE_KEYS:
            was, now = baseline.get(key), self.values.get(key, UNKNOWN)
            if was is not None and _read_now(now) and was != now:
                drifted.append(f"{key}: was {was}, now {now}")
        return drifted


def _read_now(value: str) -> bool:
    """Whether a value was read now: not unknown, nor how the screen was when it was last read."""
    return not value.startswith(UNKNOWN) and LAST_READ not in value


def _switch(value: bool | None) -> str:
    return UNKNOWN if value is None else ("on" if value else "off")


def _orientation(instance: DeviceInstance, tree: ScreenTree | None, why: str | None) -> str:
    if tree is not None:
        return ORIENTATION_NAMES.get(tree.orientation, tree.orientation)
    lies = ORIENTATION_NAMES.get(instance.orientation, instance.orientation)
    return f"{lies} {LAST_READ}{f'; {why}' if why else ''})"


async def _front_app(control: Any, udid: str, probed: ProbedState, document: Mapping[str, Any] | None) -> str:
    """The app in front: as the device's tool says it, else the app the screen's root element belongs to -- by its pid
    among the apps running where the reader says one, else by its name among theirs."""
    if probed.front_app:
        return probed.front_app
    root = _root(document) if document is not None else None
    if root is None:
        return f"{UNKNOWN} (the device's tool cannot say)"
    pid, name = root
    if pid is not None:
        return probed.running.get(pid, HOME_SCREEN)
    if not name:
        return HOME_SCREEN
    apps = sorted(set(probed.running.values()))[:FRONT_CANDIDATES]
    found = await asyncio.gather(*(_name_of(control, udid, app) for app in apps))
    named = [app for app, said in zip(apps, found, strict=True) if said == name]
    return named[0] if len(named) == 1 else f"{name} (its name on screen)"


async def _name_of(control: Any, udid: str, app: str) -> str | None:
    try:
        info = await control.app_info(udid, app)
    except DeviceControlError:
        return None
    return info.name if info is not None else None


def _root(document: Mapping[str, Any]) -> tuple[int | None, str] | None:
    """The application the screen's elements belong to, as a reader's document says it: its pid where it says one,
    and its name."""
    for element in document.get("elements") or ():
        if isinstance(element, dict) and element.get("type") == "Application":
            pid = element.get("pid")
            label = element.get("label")
            return (
                pid if isinstance(pid, int) and not isinstance(pid, bool) else None,
                label.strip() if isinstance(label, str) else "",
            )
    return None


def _alert(probed: ProbedState, tree: ScreenTree | None, document: Mapping[str, Any] | None) -> str:
    if probed.system_alert:
        return probed.system_alert
    if tree is None:
        return f"{UNKNOWN} (the screen was not read)"
    if tree.modal is not None:
        return f"an alert{f': {tree.modal.name}' if tree.modal.name else ''} is in front"
    found = _system_alert(document) if document is not None else None
    return found or "none"


def _system_alert(document: Mapping[str, Any]) -> str | None:
    """A system alert in front, as accessibility reads one (`perception.system_alert`): the frontmost application a
    root with no name, holding a few texts and buttons and nothing else -- its title, and its buttons; None for
    anything else, the home screen's icons among it."""
    for element in document.get("elements") or ():
        if not isinstance(element, dict) or element.get("type") != "Application":
            continue
        label = element.get("label")
        children = [child for child in element.get("children") or () if isinstance(child, dict)]
        if (isinstance(label, str) and label.strip()) or not children or len(children) > MOST_ELEMENTS:
            return None
        kinds = {child.get("type") for child in children}
        if "Button" not in kinds or not kinds <= ALERT_ROLES:
            return None
        texts = [str(child.get("label") or "") for child in children if child.get("type") == "StaticText"]
        buttons = [str(child.get("label") or "") for child in children if child.get("type") == "Button"]
        title = texts[0] if texts else "a system alert"
        return f"a system alert: {title} (buttons: {', '.join(buttons)})"
    return None


def _input_path(instance: DeviceInstance, probed: ProbedState) -> str:
    session = instance.session
    parts = [f"touches go through {session.input_path}"] if session is not None and session.input_path else []
    if probed.input_path:
        parts.append(probed.input_path)
    return "; ".join(parts) or f"{instance.connector} connector"


async def gather(
    manager: DeviceManager,
    actions: AgentActions,
    instance: DeviceInstance,
    apps: Sequence[str] = (),
    *,
    look: bool = True,
) -> DeviceState:
    """The device's state now. With `look`, its screen is read once -- how the app on it lies and whether an alert is
    in front, and on a simulator which app that is; without, how the app lay when the screen was last read. `apps`
    are the apps whose permissions are read, beside those running."""
    control = manager.control(instance)
    wanted = list(dict.fromkeys([*apps, *instance.launched]))
    looking = look and Capability.ELEMENT_TREE in instance.capabilities
    # The device's tool and its screen are asked at once: each answer is a program run, or a read of the screen.
    display, probed, (tree, why) = await asyncio.gather(
        _display(control, instance.udid),
        _probe(control, instance.udid, wanted),
        _look(actions, instance) if looking else _nothing(),
    )
    document: Mapping[str, Any] | None = None
    if looking:
        session = instance.session
        if tree is not None and session is not None and session.reader is not None:
            document = await _document(session.reader.accessibility)
    changed = instance.changes.changed
    status_bar = probed.status_bar or (
        "SimMirror's demo status bar" if instance.demo_status_bar or "status_bar" in changed else OWN_STATUS_BAR
    )
    running = sorted(set(probed.running.values()))
    more = f" and {len(running) - RUNNING_MAX} more" if len(running) > RUNNING_MAX else ""
    shown = ", ".join(running[:RUNNING_MAX]) + more
    permissions = "; ".join(f"{p.app} {p.service} {p.answer}" for p in probed.permissions)
    values = {
        "orientation": probed.rotation if tree is None and probed.rotation else _orientation(instance, tree, why),
        "appearance": display.appearance or UNKNOWN,
        "text_size": display.text_size or UNKNOWN,
        "contrast": _switch(display.contrast),
        "reduce_motion": _switch(display.reduce_motion if display.reduce_motion is not None else probed.reduce_motion),
        "status_bar": status_bar,
        "location": instance.overrides.get("location", NO_LOCATION),
        "front_app": await _front_app(control, instance.udid, probed, document)
        if look
        else probed.front_app or f"{UNKNOWN} (not read)",
        "running": shown or ("none" if isinstance(control, StateProbe) and probed.running == {} else UNKNOWN),
        "permissions": permissions or "none read",
        "input_path": _input_path(instance, probed),
        "system_alert": _alert(probed, tree, document) if look or probed.system_alert else f"{UNKNOWN} (not read)",
    }
    return DeviceState(values)


async def _display(control: Any, udid: str) -> DisplayState:
    try:
        found: DisplayState = await control.display(udid)
    except DeviceControlError as exc:
        logger.info("the display of %s could not be read: %s", udid, exc)
        return DisplayState()
    return found


async def _probe(control: Any, udid: str, apps: Sequence[str]) -> ProbedState:
    if not isinstance(control, StateProbe):
        return ProbedState()
    try:
        return await control.probe(udid, apps)
    except DeviceControlError as exc:
        logger.info("the state of %s could not be read: %s", udid, exc)
        return ProbedState()


async def _look(actions: AgentActions, instance: DeviceInstance) -> tuple[ScreenTree | None, str | None]:
    try:
        return await actions.look(instance), None
    except ActionError as exc:
        return None, str(exc)


async def _nothing() -> tuple[ScreenTree | None, str | None]:
    return None, None


async def _document(read: Any) -> Mapping[str, Any] | None:
    try:
        found = await read()
    except Exception:
        return None
    return found if isinstance(found, dict) else None


class Baselines:
    """Each device's baseline, by its UDID, kept in a private file -- or in memory, where there is none -- and which
    agents have been told how their device differs from its baseline."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._kept: dict[str, dict[str, str]] = {}
        #: The agents told, by their key and the device's UDID.
        self._told: set[tuple[str, str]] = set()

    def get(self, udid: str) -> dict[str, str] | None:
        return self._read().get(udid)

    def save(self, udid: str, baseline: Mapping[str, str]) -> None:
        kept = self._read()
        kept[udid] = dict(baseline)
        self._write(kept)

    def _read(self) -> dict[str, dict[str, str]]:
        if self._path is None:
            return {udid: dict(values) for udid, values in self._kept.items()}
        try:
            written = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(written, dict):
            return {}
        return {
            udid: {str(key): str(value) for key, value in values.items()}
            for udid, values in written.items()
            if isinstance(values, dict)
        }

    def _write(self, kept: dict[str, dict[str, str]]) -> None:
        if self._path is None:
            self._kept = kept
            return
        ensure_private_dir(self._path.parent)
        partial = self._path.with_suffix(".partial")
        fd = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(kept, out, indent=1)
        os.replace(partial, self._path)

    def told(self, caller: Caller, udid: str) -> bool:
        """Whether this agent was already checked against this device's baseline; it is from now on."""
        key = (caller.key, udid)
        if key in self._told:
            return True
        self._told.add(key)
        return False

    async def drift_note(
        self, manager: DeviceManager, actions: AgentActions, instance: DeviceInstance, caller: Caller
    ) -> str | None:
        """What an agent's first call on a device with a baseline starts with when the device no longer matches it:
        each difference, and how to put it back. None when it matches, has none, or the agent was told already."""
        if self.told(caller, instance.udid):
            return None
        baseline = self.get(instance.udid)
        if baseline is None:
            return None
        drifted = (await gather(manager, actions, instance)).drift(baseline)
        if not drifted:
            return None
        return (
            f"{instance.name} differs from its saved baseline -- {'; '.join(drifted)}. sim_device state with baseline: "
            '"reset" puts it back.'
        )


async def reset(
    manager: DeviceManager,
    actions: AgentActions,
    instance: DeviceInstance,
    caller: Caller,
    baseline: Mapping[str, str],
    now: DeviceState,
) -> tuple[list[str], list[str]]:
    """Put the device back to `baseline` where `now` differs from it: what was put back, and what could not be, with
    why. Each change goes through the device's change ledger, as `sim_device`'s own do."""
    changes = manager.changes(instance)
    done: list[str] = []
    left: list[str] = []
    for key in BASELINE_KEYS:
        was, is_now = baseline.get(key), now.values.get(key, UNKNOWN)
        if was is None or not _read_now(is_now) or was == is_now:
            continue
        try:
            said = await _put_back(key, was, changes, actions, instance, caller)
        except (DeviceControlError, ActionError) as exc:
            said = f"could not be put back: {exc}"
        (done if said is None else left).append(f"{key} {was}" if said is None else f"{key}: {said}")
    return done, left


async def _put_back(
    key: str, was: str, changes: Any, actions: AgentActions, instance: DeviceInstance, caller: Caller
) -> str | None:
    """Put one key back to what the baseline says: None when it was, else why it was not."""
    needs = {
        "appearance": Capability.APPEARANCE,
        "text_size": Capability.ACCESSIBILITY,
        "contrast": Capability.ACCESSIBILITY,
        "reduce_motion": Capability.ACCESSIBILITY,
        "status_bar": Capability.STATUS_BAR,
        "location": Capability.LOCATION,
        "orientation": Capability.ROTATE,
    }[key]
    if needs not in instance.capabilities:
        return f"the {instance.connector} connector showing this device cannot change it"
    if key == "appearance":
        await changes.appearance(was)
    elif key == "text_size":
        await changes.text_size(was)
    elif key in ("contrast", "reduce_motion") and was in ("on", "off"):
        await getattr(changes, key)(was == "on")
    elif key == "status_bar" and was == OWN_STATUS_BAR:
        await changes.status_bar(False)
    elif key == "location" and was == NO_LOCATION:
        await changes.clear_location()
        instance.overrides.pop("location", None)
    elif key == "orientation":
        turned = await actions.rotate(instance, caller, "portrait_upside_down" if was == "upside_down" else was)  # type: ignore[arg-type]
        if turned.orientation is not None and ORIENTATION_NAMES.get(turned.orientation, turned.orientation) != was:
            return f"the device was turned, but the app on screen does not turn to {was}"
    else:
        return f"it was {was}, which SimMirror cannot set again: set it by hand"
    return None
