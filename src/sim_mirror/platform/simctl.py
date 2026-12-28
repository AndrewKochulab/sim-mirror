# SPDX-License-Identifier: Apache-2.0
"""Typed calls on ``xcrun simctl``, each one argument vector through `xcrun.run_xcrun`.

A call that fails raises `SimctlError` carrying the line simctl printed -- except where the failure *is* the state that
was asked for: booting a device that is already booted, shutting down one that is already off, terminating an app that
is not running -- or on a device that is shut down, where nothing runs. Those succeed.

Every device id, bundle id and URL is checked before it reaches the argv, so nothing that starts with a dash is ever
read by simctl as an option.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.platform.identifiers import is_simulator_udid
from sim_mirror.platform.xcrun import XcrunResult, XcrunRunner, run_xcrun, start_xcrun

_BUNDLE_ID = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9.-]{0,254}\Z")
_PID = re.compile(r":\s*(\d+)\s*\Z")
#: How ``launchctl print`` says how many times launchd has started a job.
_RUNS = re.compile(r"^\s*runs = (\d+)\s*$", re.MULTILINE)
#: How ``launchctl list`` names a running app's job: its pid, its last exit status, then ``UIKitApplication:<bundle>[``.
_APP_JOB = re.compile(r"^\s*(\d+)\s+\S+\s+UIKitApplication:([A-Za-z0-9][A-Za-z0-9.-]*)\[", re.MULTILINE)
#: What a defaults domain or key may be named, read inside the simulator.
_DEFAULTS_NAME = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,254}\Z")
#: What simctl says for an app the device does not have (NSPOSIXErrorDomain, code 2).
_NOT_INSTALLED = "No such file or directory"

BOOTED = "Booted"
APPEARANCES = ("light", "dark")
SCREENSHOT_TYPES = ("png", "jpeg")
UI_OPTIONS = ("appearance", "content_size", "increase_contrast")
CODECS = ("h264", "hevc")
#: What simctl says of a device shut down, or on its way there, when asked for what only a booted one does.
SHUT_DOWN_STATES = ("current state: Shutdown", "current state: Shutting Down")
#: What ``simctl io recordVideo`` prints once it is taking frames.
RECORDING_STARTED = "Recording started"

#: How a long xcrun call is started: `xcrun.start_xcrun`, or a test's stand-in. Answers the process.
Starter = Callable[..., Awaitable[Any]]
#: The text sizes (content size categories) iOS has, smallest first.
CONTENT_SIZES = (
    "extra-small",
    "small",
    "medium",
    "large",
    "extra-large",
    "extra-extra-large",
    "extra-extra-extra-large",
    "accessibility-medium",
    "accessibility-large",
    "accessibility-extra-large",
    "accessibility-extra-extra-large",
    "accessibility-extra-extra-extra-large",
)


#: What an app may use, as ``simctl privacy`` names it. A simulator's notifications are not among them: no tool answers
#: for those.
PRIVACY_SERVICES = (
    "calendar",
    "camera",
    "contacts",
    "contacts-limited",
    "location",
    "location-always",
    "media-library",
    "microphone",
    "motion",
    "photos",
    "photos-add",
    "reminders",
    "siri",
)
PRIVACY_ACTIONS = ("grant", "revoke", "reset")
#: The job that keeps every app's own settings and answers for them from memory.
SETTINGS_JOB = "com.apple.cfprefsd.xpc.daemon"
#: A line of ``get_app_container … groups``: the group's id, then its folder.
_GROUP = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]{0,254})\s+(/.+)$", re.MULTILINE)


class SimctlError(DeviceControlError):
    """A simctl call that did not do what it was asked, with what simctl said."""

    result: XcrunResult | None

    def __init__(self, message: str, result: XcrunResult | None = None) -> None:
        super().__init__(message, result)


@dataclass(frozen=True)
class Device:
    udid: str
    name: str
    state: str
    runtime_id: str
    device_type_id: str
    available: bool

    @property
    def booted(self) -> bool:
        return self.state == BOOTED


@dataclass(frozen=True)
class DeviceType:
    identifier: str
    name: str
    product_family: str


@dataclass(frozen=True)
class Runtime:
    identifier: str
    name: str
    version: str
    platform: str
    available: bool
    #: What this runtime can run, newest first -- the order simctl lists them in.
    device_types: tuple[DeviceType, ...]

    @property
    def version_key(self) -> tuple[int, ...]:
        return tuple(int(part) for part in re.findall(r"\d+", self.version))


def runtime_label(runtime_id: str) -> str:
    """``com.apple.CoreSimulator.SimRuntime.iOS-26-5`` as a person says it: ``iOS 26.5``."""
    tail = runtime_id.rsplit(".", 1)[-1]
    platform, _, version = tail.partition("-")
    return f"{platform} {version.replace('-', '.')}".strip() if version else tail


def is_udid(value: object) -> bool:
    """Whether `value` is a simulator's UDID."""
    return is_simulator_udid(value)


def _udid(udid: str) -> str:
    if not is_udid(udid):
        raise SimctlError(f"not a simulator device id: {udid!r}")
    return udid


def _bundle_id(bundle_id: str) -> str:
    if not isinstance(bundle_id, str) or not _BUNDLE_ID.match(bundle_id):
        raise SimctlError(f"not a bundle identifier: {bundle_id!r}")
    return bundle_id


def _coordinate(latitude: float, longitude: float) -> str:
    """A place as simctl takes it: ``lat,lon``."""
    if not (
        isinstance(latitude, int | float)
        and isinstance(longitude, int | float)
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    ):
        raise SimctlError(f"not a place: {latitude!r}, {longitude!r}")
    return f"{latitude:.6f},{longitude:.6f}"


def _text(value: str, what: str) -> str:
    if not isinstance(value, str) or not value or value.startswith("-") or "\x00" in value:
        raise SimctlError(f"not a usable {what}: {value!r}")
    return value


class Simctl:
    """simctl, on the Xcode a scope chose."""

    def __init__(
        self, runner: XcrunRunner = run_xcrun, *, developer_dir: str = "", start: Starter = start_xcrun
    ) -> None:
        self._runner = runner
        self._developer_dir = developer_dir
        self._start = start

    @property
    def developer_dir(self) -> str:
        return self._developer_dir

    async def _run(
        self, *args: str, timeout: float = 30.0, input_data: bytes | None = None, tolerate: Sequence[str] = ()
    ) -> XcrunResult:
        result = await self._runner(
            "simctl", *args, timeout=timeout, developer_dir=self._developer_dir, input_data=input_data
        )
        if result.ok or any(marker in result.err for marker in tolerate):
            return result
        raise SimctlError(f"simctl {args[0]}: {result.message}", result)

    async def _list(self, what: str) -> dict[str, Any]:
        result = await self._run("list", what, "-j")
        try:
            data = json.loads(result.out)
        except ValueError as exc:
            raise SimctlError(f"simctl list {what} did not answer with JSON", result) from exc
        if not isinstance(data, dict):
            raise SimctlError(f"simctl list {what} did not answer with an object", result)
        return data

    # -- what there is ----------------------------------------------------------------------------------------------

    async def devices(self) -> list[Device]:
        found: list[Device] = []
        for runtime_id, entries in (await self._list("devices")).get("devices", {}).items():
            for entry in entries or []:
                found.append(
                    Device(
                        udid=str(entry.get("udid", "")),
                        name=str(entry.get("name", "")),
                        state=str(entry.get("state", "")),
                        runtime_id=str(runtime_id),
                        device_type_id=str(entry.get("deviceTypeIdentifier", "")),
                        available=bool(entry.get("isAvailable", False)),
                    )
                )
        return found

    async def device(self, udid: str) -> Device | None:
        _udid(udid)
        return next((device for device in await self.devices() if device.udid == udid), None)

    async def runtimes(self) -> list[Runtime]:
        found: list[Runtime] = []
        for entry in (await self._list("runtimes")).get("runtimes", []) or []:
            types = tuple(
                DeviceType(
                    identifier=str(kind.get("identifier", "")),
                    name=str(kind.get("name", "")),
                    product_family=str(kind.get("productFamily", "")),
                )
                for kind in entry.get("supportedDeviceTypes") or []
            )
            found.append(
                Runtime(
                    identifier=str(entry.get("identifier", "")),
                    name=str(entry.get("name", "")),
                    version=str(entry.get("version", "")),
                    platform=str(entry.get("platform", "")),
                    available=bool(entry.get("isAvailable", False)),
                    device_types=types,
                )
            )
        return found

    # -- a device's life ----------------------------------------------------------------------------------------------

    async def create(self, name: str, device_type_id: str, runtime_id: str) -> str:
        result = await self._run(
            "create",
            _text(name, "device name"),
            _text(device_type_id, "device type"),
            _text(runtime_id, "runtime"),
            timeout=60.0,
        )
        udid = result.out.strip()
        if not is_udid(udid):
            raise SimctlError(f"simctl create answered with no device id: {result.message}", result)
        return udid

    async def boot(self, udid: str) -> None:
        await self._run("boot", _udid(udid), timeout=120.0, tolerate=("current state: Booted",))

    async def bootstatus(self, udid: str, *, timeout: float = 180.0) -> None:
        """Wait until the device has finished booting -- SpringBoard up, not merely "Booted"."""
        await self._run("bootstatus", _udid(udid), "-b", timeout=timeout)

    async def shutdown(self, udid: str) -> None:
        await self._run("shutdown", _udid(udid), timeout=60.0, tolerate=("current state: Shutdown",))

    async def delete(self, udid: str) -> None:
        await self._run("delete", _udid(udid), timeout=60.0)

    # -- apps and the screen ------------------------------------------------------------------------------------------

    async def install(self, udid: str, app_path: str) -> None:
        await self._run("install", _udid(udid), _text(app_path, "app path"), timeout=300.0)

    async def launch(
        self, udid: str, bundle_id: str, args: Sequence[str] = (), *, terminate_running: bool = False
    ) -> int | None:
        """Launch an app, answering its pid when simctl says it; `terminate_running` ends a running copy first."""
        for arg in args:
            if not isinstance(arg, str) or "\x00" in arg:
                raise SimctlError(f"not a usable launch argument: {arg!r}")
        fresh = ("--terminate-running-process",) if terminate_running else ()
        result = await self._run("launch", *fresh, _udid(udid), _bundle_id(bundle_id), *args, timeout=60.0)
        match = _PID.search(result.out.strip())
        return int(match.group(1)) if match else None

    async def terminate(self, udid: str, bundle_id: str) -> bool:
        """Quit an app, answering whether one was running: simctl's "found nothing to terminate" is not an error, and
        neither is a device that is shut down, where nothing runs."""
        result = await self._run(
            "terminate", _udid(udid), _bundle_id(bundle_id), tolerate=("found nothing to terminate", *SHUT_DOWN_STATES)
        )
        return result.ok

    async def app_container(self, udid: str, bundle_id: str) -> Path | None:
        """Where an installed app's bundle is, or None when the device has no app with that bundle id."""
        result = await self._run(
            "get_app_container", _udid(udid), _bundle_id(bundle_id), "app", tolerate=(_NOT_INSTALLED,)
        )
        found = result.out.strip()
        return Path(found) if result.ok and found.startswith("/") else None

    async def app_data(self, udid: str, bundle_id: str) -> Path | None:
        """Where a booted device keeps what an installed app wrote, or None when it has no app with that bundle id."""
        result = await self._run(
            "get_app_container", _udid(udid), _bundle_id(bundle_id), "data", tolerate=(_NOT_INSTALLED,)
        )
        found = result.out.strip()
        return Path(found) if result.ok and found.startswith("/") else None

    async def app_groups(self, udid: str, bundle_id: str) -> dict[str, Path]:
        """The folders an installed app shares with others of its maker, by the group's id."""
        result = await self._run("get_app_container", _udid(udid), _bundle_id(bundle_id), "groups")
        return {group: Path(folder.strip()) for group, folder in _GROUP.findall(result.out)}

    async def forget_settings(self, udid: str) -> None:
        """Have the apps' own settings read from their files again. A job of the device answers for them from memory
        and would not notice files that were put there; it starts again when it is next asked."""
        await self._run("spawn", _udid(udid), "launchctl", "stop", SETTINGS_JOB, timeout=10.0)

    async def privacy(self, udid: str, action: str, service: str, bundle_id: str) -> None:
        """Allow an app something (``grant``), refuse it (``revoke``), or have it ask again (``reset``). The app may be
        ended by it."""
        if action not in PRIVACY_ACTIONS or service not in PRIVACY_SERVICES:
            raise SimctlError(f"not a permission: {action!r} {service!r}")
        await self._run("privacy", _udid(udid), action, service, _bundle_id(bundle_id))

    async def push(self, udid: str, bundle_id: str, payload: bytes) -> None:
        """Have a push message arrive for an app. What it says goes in as input and into no list of programs."""
        await self._run("push", _udid(udid), _bundle_id(bundle_id), "-", input_data=payload)

    async def add_media(self, udid: str, paths: Sequence[str]) -> None:
        """Put pictures into the device's library. Nothing takes one out again but a hand on the device."""
        if not paths:
            raise SimctlError("no picture was named")
        await self._run("addmedia", _udid(udid), *(_text(path, "picture") for path in paths), timeout=120.0)

    async def openurl(self, udid: str, url: str) -> None:
        await self._run("openurl", _udid(udid), _text(url, "URL"))

    async def pbcopy(self, udid: str, text: str) -> None:
        """Put text on the device's pasteboard -- how any Unicode reaches a field, whatever the keyboard layout."""
        await self._run("pbcopy", _udid(udid), input_data=text.encode("utf-8"))

    async def getenv(self, udid: str, name: str) -> str | None:
        """An environment variable of a booted device's launchd -- ``RWI_LISTEN_SOCKET``, its web inspector's socket --
        or None when it has none."""
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", name):
            raise SimctlError(f"not an environment variable's name: {name!r}")
        result = await self._run("getenv", _udid(udid), name, tolerate=("while not booting or booted",))
        value = result.out.strip()
        # simctl says "'NAME' not found", and succeeds, for a variable the device does not have.
        return value if result.ok and value and not value.endswith("not found") else None

    async def appearance(self, udid: str, mode: str) -> None:
        if mode not in APPEARANCES:
            raise SimctlError(f"not an appearance: {mode!r}")
        await self._run("ui", _udid(udid), "appearance", mode)

    async def ui(self, udid: str, option: str) -> str:
        """What one of the device's UI options is now -- ``appearance``, ``content_size`` or ``increase_contrast`` --
        as simctl prints it; ``unknown`` or ``unsupported`` when it cannot say."""
        if option not in UI_OPTIONS:
            raise SimctlError(f"not a UI option: {option!r}")
        return (await self._run("ui", _udid(udid), option)).out.strip()

    async def content_size(self, udid: str, size: str) -> None:
        """Set the preferred text size (Dynamic Type), by the content size category's name."""
        if size not in CONTENT_SIZES:
            raise SimctlError(f"not a text size: {size!r}")
        await self._run("ui", _udid(udid), "content_size", size)

    async def increase_contrast(self, udid: str, on: bool) -> None:
        await self._run("ui", _udid(udid), "increase_contrast", "enabled" if on else "disabled")

    async def status_bar(self, udid: str, overrides: Sequence[str]) -> None:
        """Override the status bar with simctl's own flags, such as ``--time 9:41``."""
        if not overrides or any(not isinstance(flag, str) or "\x00" in flag for flag in overrides):
            raise SimctlError("a status bar override needs its flags")
        await self._run("status_bar", _udid(udid), "override", *overrides)

    async def clear_status_bar(self, udid: str) -> None:
        await self._run("status_bar", _udid(udid), "clear")

    async def location(self, udid: str, latitude: float, longitude: float) -> None:
        """Put the device at one place."""
        await self._run("location", _udid(udid), "set", _coordinate(latitude, longitude))

    async def route(self, udid: str, waypoints: Sequence[tuple[float, float]], speed: float) -> None:
        """Move the device along waypoints, at `speed` metres a second."""
        if len(waypoints) < 2 or not 0 < speed <= 1000:
            raise SimctlError("a route needs two waypoints or more and a speed of up to 1000 m/s")
        points = [_coordinate(latitude, longitude) for latitude, longitude in waypoints]
        await self._run("location", _udid(udid), "start", f"--speed={speed:g}", *points)

    async def clear_location(self, udid: str) -> None:
        await self._run("location", _udid(udid), "clear")

    async def screenshot(self, udid: str, *, kind: str = "jpeg") -> bytes:
        """The screen as an image. simctl writes it to the path it is given and nothing to stdout -- `-` there is a
        file called "-" in the working folder, not stdout -- so it writes to a folder of this call's own, which is read
        back and removed."""
        if kind not in SCREENSHOT_TYPES:
            raise SimctlError(f"not a screenshot type: {kind!r}")
        with tempfile.TemporaryDirectory(prefix="sim-mirror-shot-") as folder:
            path = Path(folder) / f"screen.{kind}"
            result = await self._run("io", _udid(udid), "screenshot", f"--type={kind}", str(path), timeout=15.0)
            data = path.read_bytes() if path.is_file() else b""
        if not data:
            raise SimctlError("simctl io screenshot wrote no image", result)
        return data

    async def start_recording(self, udid: str, path: Path, *, codec: str, log_path: Path) -> Any:
        """Start recording the screen into `path`, answering the process: it runs until it is sent SIGINT, which
        finalizes the movie. It prints `RECORDING_STARTED` to its log once the first frame is taken."""
        if codec not in CODECS:
            raise SimctlError(f"not a codec: {codec!r}")
        try:
            return await self._start(
                "simctl",
                "io",
                _udid(udid),
                "recordVideo",
                f"--codec={codec}",
                "--force",
                _text(str(path), "recording path"),
                log_path=log_path,
                developer_dir=self._developer_dir,
            )
        except FileNotFoundError as exc:
            raise SimctlError(str(exc)) from exc

    async def job_runs(self, udid: str, label: str) -> int | None:
        """How many times the booted device's launchd has started the job `label` -- a count that starts again at every
        boot -- or None when it does not say: no such job, or a device that is not booted."""
        argv = ("spawn", _udid(udid), "launchctl", "print", f"user/foreground/{_bundle_id(label)}")
        try:
            result = await self._run(*argv, timeout=10.0)
        except SimctlError:
            return None
        found = _RUNS.search(result.out)
        return int(found.group(1)) if found else None

    async def status_bar_overrides(self, udid: str) -> list[str]:
        """What the status bar is overridden with now, one ``Name: value`` line each; none for the device's own."""
        result = await self._run("status_bar", _udid(udid), "list")
        return [
            line.strip()
            for line in result.out.splitlines()
            if ":" in line and not line.startswith("Current Status Bar Overrides") and not line.startswith("=")
        ]

    async def running_apps(self, udid: str) -> dict[int, str]:
        """The apps running on the booted device, by pid: each app's job as its launchd lists it."""
        result = await self._run("spawn", _udid(udid), "launchctl", "list", timeout=10.0)
        return {int(pid): bundle for pid, bundle in _APP_JOB.findall(result.out)}

    async def default(self, udid: str, domain: str, key: str) -> str | None:
        """One of the booted device's own defaults, as ``defaults read`` prints it; None when it is not set."""
        if not _DEFAULTS_NAME.match(domain) or not _DEFAULTS_NAME.match(key):
            raise SimctlError(f"not a defaults domain and key: {domain!r} {key!r}")
        try:
            result = await self._run("spawn", _udid(udid), "defaults", "read", domain, key, timeout=10.0)
        except SimctlError:
            return None
        return result.out.strip()

    async def log_show(self, udid: str, *, since_s: int, predicate: str) -> str:
        """The device's unified log for the last `since_s` seconds that `predicate` matches, compact."""
        result = await self._run(
            "spawn",
            _udid(udid),
            "log",
            "show",
            "--last",
            f"{int(since_s)}s",
            "--style",
            "compact",
            "--predicate",
            _text(predicate, "log predicate"),
            timeout=30.0,
        )
        return result.out
