# SPDX-License-Identifier: Apache-2.0
"""What SimMirror asks of a device's own tools, whichever kind of device it is.

A connector owns a device's screen, input and element tree; everything else -- installing and launching apps, opening
a URL, the pasteboard, light and dark, the log -- goes through the device's own tool: simctl for a simulator, devicectl
for a real device. `DeviceControl` is what the tools and the core ask for, so neither knows which it is talking to;
`SimulatorControl` is simctl's side of it. What a device's tool cannot do is not here as a stub: its connector leaves
the capability out, and the tool asking is refused before it calls.
"""

from __future__ import annotations

import asyncio
import json
import os
import plistlib
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable
from urllib.parse import unquote, urlparse

from sim_mirror.connectors.native.connector import DTUHID_JOB
from sim_mirror.platform.device_data import Permission, device_data_dir, installed_apps, permissions
from sim_mirror.platform.devicectl import Devicectl, DevicectlError, text_size_name
from sim_mirror.platform.simctl import APPEARANCES, CONTENT_SIZES, Simctl, SimctlError

if TYPE_CHECKING:
    from sim_mirror.core.conditions import ConditionTool

#: The text sizes a device takes, smallest first.
TEXT_SIZES = CONTENT_SIZES


@dataclass(frozen=True)
class InstalledApp:
    """An app installed on a device, as its tool reads it."""

    bundle_id: str
    name: str
    version: str
    #: Where it is installed: a folder on this Mac for a simulator, a ``file://`` URL on a real device.
    location: str
    #: Its Info.plist, where the device's tool lets it be read -- a simulator's; None on a real device.
    info: dict[str, Any] | None = None


#: The largest Info.plist read from an installed app.
INFO_MAX = 4_000_000


def _info_plist(bundle: Path) -> dict[str, Any] | None:
    try:
        raw = (bundle / "Info.plist").read_bytes()
        info = plistlib.loads(raw) if len(raw) <= INFO_MAX else None
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    return info if isinstance(info, dict) else None


def bundle_executable(url: str) -> str | None:
    """The executable an app's bundle runs, by the bundle's name -- ``August`` for ``file:///…/August.app/`` -- as
    Xcode names both after the product; None for what is not an ``.app``."""
    name = unquote(urlparse(url).path).rstrip("/").rsplit("/", 1)[-1]
    return name.removesuffix(".app") if name.endswith(".app") and len(name) > len(".app") else None


def _process_names(bundle_id: str, executable: str | None) -> list[str]:
    """The names an app's process may have in a log: its executable, then the bundle id's last part."""
    names = [executable] if executable else []
    last = bundle_id.rsplit(".", 1)[-1]
    return names if last in names else [*names, last]


def _bundled(bundle_id: str, bundle: Path, info: dict[str, Any]) -> InstalledApp:
    """An app as its bundle on this Mac says it."""
    name = info.get("CFBundleDisplayName") or info.get("CFBundleName") or bundle.stem
    short, build = info.get("CFBundleShortVersionString", ""), info.get("CFBundleVersion", "")
    version = f"{short} ({build})" if short and build and short != build else str(short or build)
    return InstalledApp(bundle_id, str(name), version, str(bundle), info)


class AppControl(Protocol):
    """Apps on a device, and URLs opened in them."""

    async def install(self, udid: str, app_path: str) -> None: ...

    async def app_info(self, udid: str, bundle_id: str) -> InstalledApp | None:
        """An installed app, or None when the device has no app with that bundle id."""
        ...

    async def launch(
        self, udid: str, bundle_id: str, args: Sequence[str] = (), *, terminate_running: bool = False
    ) -> int | None:
        """Launch an app, answering its pid when the tool says it; `terminate_running` ends a running copy first."""
        ...

    async def terminate(self, udid: str, bundle_id: str) -> bool:
        """Quit an app, answering whether one was running."""
        ...

    async def openurl(self, udid: str, url: str) -> None: ...


@runtime_checkable
class AppLister(Protocol):
    """A device's tool that can say which apps are installed: those a person or a build put there."""

    async def installed(self, udid: str) -> list[InstalledApp]: ...


class LogReader(Protocol):
    async def logs(self, udid: str, *, since_s: int, bundle_id: str | None) -> list[str]:
        """The device's log lines of the last `since_s` seconds: an app's, when `bundle_id` names one, else the errors
        and faults. Oldest first, one line each, without a header."""
        ...


class Pasteboard(Protocol):
    async def pbcopy(self, udid: str, text: str) -> None:
        """Put text on the device's pasteboard."""
        ...


@dataclass(frozen=True)
class DisplayState:
    """How a device looks now; None for what its tool cannot say."""

    appearance: str | None = None
    text_size: str | None = None
    contrast: bool | None = None
    reduce_motion: bool | None = None


class Display(Protocol):
    """How a device looks: light or dark, its text size, and the accessibility settings that change what is drawn."""

    async def display(self, udid: str) -> DisplayState:
        """How the device looks now, so a change can be put back."""
        ...

    async def appearance(self, udid: str, mode: str) -> None:
        """Switch the device to ``light`` or ``dark``."""
        ...

    async def text_size(self, udid: str, size: str) -> None:
        """Set the preferred text size, by content size category (`TEXT_SIZES`)."""
        ...

    async def contrast(self, udid: str, on: bool) -> None: ...

    async def reduce_motion(self, udid: str, on: bool) -> None: ...


class StatusBar(Protocol):
    async def demo_status_bar(self, udid: str) -> None:
        """A status bar for a demo: 9:41, full signal and a full battery."""
        ...

    async def clear_status_bar(self, udid: str) -> None: ...


@runtime_checkable
class Quiet(Protocol):
    """A device that can be kept from showing notifications while it is recorded: an Android device's Do Not
    Disturb. Neither simctl nor devicectl can turn an iPhone's Focus on."""

    async def quiet(self, udid: str) -> str | None:
        """Turn notifications off; answers what to give back, or None when they already were."""
        ...

    async def unquiet(self, udid: str, was: str) -> None: ...


class Place(Protocol):
    """Where the device believes it is."""

    async def locate(self, udid: str, latitude: float, longitude: float) -> None: ...

    async def route(self, udid: str, waypoints: Sequence[tuple[float, float]], speed: float) -> None:
        """Move along waypoints at `speed` metres a second."""
        ...

    async def clear_location(self, udid: str) -> None: ...


class DeviceControl(AppControl, LogReader, Pasteboard, Display, StatusBar, Place, Protocol):
    """Everything SimMirror asks of a device's own tool."""


@dataclass(frozen=True)
class ProbedState:
    """What a device's own tool says of it beyond how it looks (`DisplayState`); None for what it cannot say."""

    #: Its status bar: ``the device's own``, or what it is overridden with.
    status_bar: str | None = None
    reduce_motion: bool | None = None
    #: The apps running now, by pid, where the tool lists them.
    running: Mapping[int, str] = field(default_factory=dict)
    #: The app in front, where the tool can say.
    front_app: str | None = None
    #: What the device has answered for each app's permissions, where the tool can read them.
    permissions: tuple[Permission, ...] = ()
    #: A system dialog in front of the app -- a permission prompt, an app not responding -- where the tool can say.
    system_alert: str | None = None
    #: Which way the device's display is turned, where the tool keeps it apart from the app: an Android device's.
    rotation: str | None = None
    #: Which input path reached the device first since it booted, where that decides which it takes: a simulator's.
    input_path: str | None = None


@runtime_checkable
class StateProbe(Protocol):
    """A device's tool that can say more of the device's state than how it looks (`device_state`)."""

    async def probe(self, udid: str, apps: Sequence[str]) -> ProbedState:
        """What the device's tool says of it now; permissions for `apps`, and for those it finds running."""
        ...


#: What a simulator whose dtuhid job launchd has started -- or not -- since it booted takes touches through.
INPUT_PATHS = {
    True: "dtuhid reached this boot first or since: it takes dtuhid",
    False: "dtuhid has not reached this boot: Indigo or nothing so far",
}
#: The bundle ids of the system's own apps, which run on every simulator.
SYSTEM_APPS = "com.apple."
#: The most apps whose permissions are read at once.
PROBED_APPS = 8


#: The changes a device's tool may put back exactly (`ExactRestore`): each kind of change, and turning the device.
EXACT_CHANGES = ("appearance", "text_size", "contrast", "reduce_motion", "status_bar", "rotation")


@runtime_checkable
class ExactRestore(Protocol):
    """A device's tool that reads what a change replaces exactly, and writes it back so.

    A simulator's or an iPhone's tool says how a device looks only in the words SimMirror sets it with -- a text size
    category, contrast on or off -- and is put back in them (`DisplayState`). An Android device's settings say more:
    a font scale of 1.15, animations at half speed, a night mode on a schedule. Its tool keeps what it read as it was,
    so a person's own phone gets back exactly what it had, not the nearest thing SimMirror could have set.
    """

    async def saved(self, udid: str, what: str) -> Any:
        """What a change of `what` (`EXACT_CHANGES`) replaces, as written down to be put back: plain JSON."""
        ...

    async def put_back(self, udid: str, what: str, saved: Any) -> None:
        """Put back what `saved` says the device had before a change of `what`."""
        ...


#: simctl's flags for the demo status bar.
DEMO_STATUS_BAR = (
    "--time",
    "9:41",
    "--dataNetwork",
    "wifi",
    "--wifiMode",
    "active",
    "--wifiBars",
    "3",
    "--cellularMode",
    "active",
    "--cellularBars",
    "4",
    "--batteryState",
    "charged",
    "--batteryLevel",
    "100",
)
#: What simctl prints for a switch.
_SWITCH = {"enabled": True, "disabled": False}


class SimulatorControl:
    """`DeviceControl` for a simulator, through simctl."""

    def __init__(self, simctl: Simctl) -> None:
        self.simctl = simctl

    def conditions(self) -> ConditionTool:
        """What a walkthrough may need of it beside its look and its place."""
        from sim_mirror.core.simulator_conditions import SimulatorConditions

        return SimulatorConditions(self.simctl)

    async def install(self, udid: str, app_path: str) -> None:
        await self.simctl.install(udid, app_path)

    async def app_info(self, udid: str, bundle_id: str) -> InstalledApp | None:
        bundle = await self.simctl.app_container(udid, bundle_id)
        if bundle is None:
            return None
        return _bundled(bundle_id, bundle, _info_plist(bundle) or {})

    async def installed(self, udid: str) -> list[InstalledApp]:
        """Read from the simulator's own folder: simctl's list says no version, and names the system's apps too."""

        def read() -> list[InstalledApp]:
            found = []
            for bundle in installed_apps(device_data_dir(udid, env=os.environ)):
                info = _info_plist(bundle)
                bundle_id = info.get("CFBundleIdentifier") if info is not None else None
                if info is not None and isinstance(bundle_id, str):
                    found.append(_bundled(bundle_id, bundle, info))
            return found

        return await asyncio.to_thread(read)

    async def launch(
        self, udid: str, bundle_id: str, args: Sequence[str] = (), *, terminate_running: bool = False
    ) -> int | None:
        return await self.simctl.launch(udid, bundle_id, args, terminate_running=terminate_running)

    async def terminate(self, udid: str, bundle_id: str) -> bool:
        return await self.simctl.terminate(udid, bundle_id)

    async def openurl(self, udid: str, url: str) -> None:
        await self.simctl.openurl(udid, url)

    async def pbcopy(self, udid: str, text: str) -> None:
        await self.simctl.pbcopy(udid, text)

    async def appearance(self, udid: str, mode: str) -> None:
        await self.simctl.appearance(udid, mode)

    async def display(self, udid: str) -> DisplayState:
        appearance, size, contrast = await asyncio.gather(
            self.simctl.ui(udid, "appearance"),
            self.simctl.ui(udid, "content_size"),
            self.simctl.ui(udid, "increase_contrast"),
        )
        return DisplayState(
            appearance=appearance if appearance in APPEARANCES else None,
            text_size=size if size in TEXT_SIZES else None,
            contrast=_SWITCH.get(contrast),
        )

    async def text_size(self, udid: str, size: str) -> None:
        await self.simctl.content_size(udid, size)

    async def contrast(self, udid: str, on: bool) -> None:
        await self.simctl.increase_contrast(udid, on)

    async def reduce_motion(self, udid: str, on: bool) -> None:
        raise SimctlError("A simulator's reduce motion cannot be set: simctl has no way to. A real device's can.")

    async def demo_status_bar(self, udid: str) -> None:
        await self.simctl.status_bar(udid, DEMO_STATUS_BAR)

    async def clear_status_bar(self, udid: str) -> None:
        await self.simctl.clear_status_bar(udid)

    async def locate(self, udid: str, latitude: float, longitude: float) -> None:
        await self.simctl.location(udid, latitude, longitude)

    async def route(self, udid: str, waypoints: Sequence[tuple[float, float]], speed: float) -> None:
        await self.simctl.route(udid, waypoints, speed)

    async def clear_location(self, udid: str) -> None:
        await self.simctl.clear_location(udid)

    async def probe(self, udid: str, apps: Sequence[str]) -> ProbedState:
        """Its status bar's overrides, reduce motion from its own defaults, the apps running, which input path has
        reached it since it booted, and the permissions its data folder keeps for `apps` and the apps running."""
        # Each is a program run inside the simulator, so all are asked at once.
        overrides, motion, running, runs = await asyncio.gather(
            self.simctl.status_bar_overrides(udid),
            self.simctl.default(udid, "com.apple.Accessibility", "ReduceMotionEnabled"),
            self.simctl.running_apps(udid),
            self.simctl.job_runs(udid, DTUHID_JOB),
        )
        # The system's own apps run all the time and ask for little: only those asked about are read.
        theirs = sorted(app for app in running.values() if not app.startswith(SYSTEM_APPS))
        wanted = list(dict.fromkeys([*apps, *theirs]))[:PROBED_APPS]
        return ProbedState(
            status_bar=("overridden: " + ", ".join(overrides)) if overrides else "the device's own",
            reduce_motion={"1": True, "0": False}.get(motion or ""),
            running=running,
            permissions=tuple(permissions(device_data_dir(udid, env=os.environ), wanted)),
            input_path=None if runs is None else INPUT_PATHS[runs > 0],
        )

    async def logs(self, udid: str, *, since_s: int, bundle_id: str | None) -> list[str]:
        if bundle_id is not None:
            names = _process_names(bundle_id, await self._executable(udid, bundle_id))
            processes = " OR ".join(f'process == "{name}"' for name in names if '"' not in name and "\\" not in name)
            predicate = f'subsystem == "{bundle_id}" OR {processes}'
        else:
            predicate = "messageType == error OR messageType == fault"
        shown = await self.simctl.log_show(udid, since_s=since_s, predicate=predicate)
        # simctl's first line is the column header.
        return [row for row in shown.splitlines()[1:] if row.strip()]

    async def _executable(self, udid: str, bundle_id: str) -> str | None:
        """The executable an installed app runs, which names its process: its Info.plist's, else its bundle's name.
        None when the app is not installed or simctl cannot say where it is."""
        try:
            bundle = await self.simctl.app_container(udid, bundle_id)
        except SimctlError:
            return None
        if bundle is None:
            return None
        executable = (_info_plist(bundle) or {}).get("CFBundleExecutable")
        return executable if isinstance(executable, str) and executable else bundle.stem


class DeviceLogs(Protocol):
    """A real device's log as SimMirror keeps it while the device is attached."""

    def lines(
        self, udid: str, *, since_s: int, bundle_id: str | None, executable: str | None = None
    ) -> list[str] | None:
        """The device's log lines of the last `since_s` seconds -- an app's, its process named as its `executable` when
        that is known, or errors and faults -- or None when nothing of this device's is kept."""
        ...


class NoDeviceLogs:
    """Where no real device's log is kept."""

    def lines(
        self, udid: str, *, since_s: int, bundle_id: str | None, executable: str | None = None
    ) -> list[str] | None:
        return None


class PhysicalControl:
    """`DeviceControl` for a real device, through devicectl.

    A real device's status bar cannot be set: it shows a demo one by itself while its screen is mirrored over a
    cable, so taking one away is nothing to do.
    """

    def __init__(
        self,
        devicectl: Devicectl,
        logs: DeviceLogs | None = None,
        *,
        executables: dict[tuple[str, str], str] | None = None,
    ) -> None:
        self.devicectl = devicectl
        self._logs = logs or NoDeviceLogs()
        #: Each app's executable by device and bundle id, as its bundle names it: kept by whoever makes the control, so
        #: devicectl is asked once.
        self._executables = executables if executables is not None else {}

    async def install(self, udid: str, app_path: str) -> None:
        await self.devicectl.install(udid, app_path)

    async def app_info(self, udid: str, bundle_id: str) -> InstalledApp | None:
        """What devicectl says of an app: its name, version and where it is. Its Info.plist is not read off it."""
        found = [app for app in await self.devicectl.apps(udid, bundle_id=bundle_id) if app.bundle_id == bundle_id]
        return InstalledApp(bundle_id, found[0].name, found[0].version, found[0].url) if found else None

    async def installed(self, udid: str) -> list[InstalledApp]:
        return [InstalledApp(app.bundle_id, app.name, app.version, app.url) for app in await self.devicectl.apps(udid)]

    async def launch(
        self, udid: str, bundle_id: str, args: Sequence[str] = (), *, terminate_running: bool = False
    ) -> int | None:
        return await self.devicectl.launch(udid, bundle_id, args, terminate_running=terminate_running)

    async def terminate(self, udid: str, bundle_id: str) -> bool:
        """Quit an app: the process running from its bundle, found by where each process runs from."""
        app = next(
            (app for app in await self.devicectl.apps(udid, bundle_id=bundle_id) if app.bundle_id == bundle_id), None
        )
        if app is None or not app.url:
            return False
        bundle = app.url if app.url.endswith("/") else app.url + "/"
        running = [process for process in await self.devicectl.processes(udid) if process.executable.startswith(bundle)]
        for process in running:
            await self.devicectl.terminate(udid, process.pid)
        return bool(running)

    async def openurl(self, udid: str, url: str) -> None:
        await self.devicectl.open_url(udid, url)

    async def pbcopy(self, udid: str, text: str) -> None:
        await self.devicectl.pbcopy(udid, text)

    async def display(self, udid: str) -> DisplayState:
        said = await self.devicectl.appearance(udid)
        style = said.get("userInterfaceStyle")
        contrast = said.get("increaseContrast")
        motion = said.get("reduceMotion")
        return DisplayState(
            appearance=style if style in APPEARANCES else None,
            text_size=text_size_name(said.get("textSize")),
            contrast=contrast if isinstance(contrast, bool) else None,
            reduce_motion=motion.get("enabled") if isinstance(motion, dict) else None,
        )

    async def appearance(self, udid: str, mode: str) -> None:
        await self.devicectl.set_appearance(udid, mode=mode)

    async def text_size(self, udid: str, size: str) -> None:
        await self.devicectl.set_appearance(udid, text_size=size)

    async def contrast(self, udid: str, on: bool) -> None:
        await self.devicectl.set_appearance(udid, increase_contrast="on" if on else "off")

    async def reduce_motion(self, udid: str, on: bool) -> None:
        await self.devicectl.set_appearance(udid, reduce_motion="on" if on else "off")

    async def demo_status_bar(self, udid: str) -> None:
        raise DevicectlError(
            "A real device's status bar cannot be set; it shows 9:41 by itself while its screen is mirrored over a "
            "cable."
        )

    async def clear_status_bar(self, udid: str) -> None:
        return None

    async def locate(self, udid: str, latitude: float, longitude: float) -> None:
        await self.devicectl.locate(udid, latitude, longitude)

    async def route(self, udid: str, waypoints: Sequence[tuple[float, float]], speed: float) -> None:
        route = {
            "mode": "interval",
            "interval": 1.0,
            "speed": speed,
            "waypoints": [{"latitude": latitude, "longitude": longitude} for latitude, longitude in waypoints],
        }
        with tempfile.TemporaryDirectory(prefix="sim-mirror-route-") as folder:
            path = Path(folder) / "route.json"
            path.write_text(json.dumps(route), encoding="utf-8")
            await self.devicectl.route(udid, path)

    async def clear_location(self, udid: str) -> None:
        await self.devicectl.clear_location(udid)

    async def logs(self, udid: str, *, since_s: int, bundle_id: str | None) -> list[str]:
        executable = None if bundle_id is None else await self._executable(udid, bundle_id)
        kept = self._logs.lines(udid, since_s=since_s, bundle_id=bundle_id, executable=executable)
        if kept is None:
            raise DevicectlError(
                "A real device's log is read over its cable: plug it in, and SimMirror keeps its log while it drives "
                "the device."
            )
        return kept

    async def _executable(self, udid: str, bundle_id: str) -> str | None:
        """The executable an installed app runs, which names its process in the device's log, from where devicectl
        says its bundle is. None when the app is not there or devicectl cannot say -- and then asked again next time."""
        key = (udid, bundle_id)
        if key not in self._executables:
            try:
                apps = await self.devicectl.apps(udid, bundle_id=bundle_id)
            except DevicectlError:
                return None
            found = next((bundle_executable(app.url) for app in apps if app.bundle_id == bundle_id), None)
            if found is None:
                return None
            self._executables[key] = found
        return self._executables[key]
