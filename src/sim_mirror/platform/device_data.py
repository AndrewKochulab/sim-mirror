# SPDX-License-Identifier: Apache-2.0
"""Where a simulator keeps its data on the Mac.

Every simulator in Xcode's default device set has a folder of its own, ``~/Library/Developer/CoreSimulator/Devices/
<udid>/data``, which its apps see as ``SIMULATOR_SHARED_RESOURCES_DIRECTORY``. An app built with SimMirror's debug SDK
says there where it listens (`connectors.app`). SimMirror only uses the default set, so the folder is worked out rather
than asked of simctl, which would cost a program run on every snapshot.

What a simulator has answered for each app's permissions is read from that folder too (`permissions`): simctl can
grant, revoke and reset a permission, but cannot say what one is.

``SIM_MIRROR_SIMULATOR_DEVICES_DIR`` moves the devices folder, which is how tests keep away from the Mac's real one.
"""

from __future__ import annotations

import contextlib
import plistlib
import sqlite3
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path

from sim_mirror.platform.simctl import is_udid

DEVICES_DIR_ENV = "SIM_MIRROR_SIMULATOR_DEVICES_DIR"


def devices_dir(env: Mapping[str, str], home: Path | None = None) -> Path:
    """The folder that holds every simulator of Xcode's default device set."""
    raw = env.get(DEVICES_DIR_ENV, "").strip()
    if raw:
        return Path(raw).expanduser()
    return (home if home is not None else Path.home()) / "Library" / "Developer" / "CoreSimulator" / "Devices"


def device_data_dir(udid: str, *, env: Mapping[str, str], home: Path | None = None) -> Path:
    """A simulator's data folder. Anything but a device id is refused, so no path can be made to reach elsewhere."""
    if not is_udid(udid):
        raise ValueError(f"not a simulator device id: {udid!r}")
    return devices_dir(env, home) / udid / "data"


#: Where a simulator keeps the apps installed on it, each bundle in a folder of its own beside what says whose it is.
APPS = Path("Containers") / "Bundle" / "Application"
#: The most installed apps read.
APPS_MAX = 200


def installed_apps(data_dir: Path) -> list[Path]:
    """The bundles of the apps installed on the simulator whose data folder this is: those a person, a build or an
    agent put there, never the system's own, which are kept with its runtime."""
    return sorted((data_dir / APPS).glob("*/*.app"), key=lambda bundle: bundle.name.casefold())[:APPS_MAX]


#: The permissions a simulator keeps in its TCC database, by TCC's name for each, named as ``simctl privacy`` names
#: them. Location is kept by locationd instead (`LOCATION_CLIENTS`).
TCC_SERVICES = {
    "kTCCServiceAddressBook": "contacts",
    "kTCCServiceCalendar": "calendar",
    "kTCCServiceCamera": "camera",
    "kTCCServiceMediaLibrary": "media-library",
    "kTCCServiceMicrophone": "microphone",
    "kTCCServiceMotion": "motion",
    "kTCCServicePhotos": "photos",
    "kTCCServicePhotosAdd": "photos-add",
    "kTCCServiceReminders": "reminders",
    "kTCCServiceSiri": "siri",
}
#: What a TCC row's ``auth_value`` says: 0 denied, 2 allowed, 3 limited (1 is not yet asked, and not shown).
TCC_ANSWERS = {0: "denied", 2: "granted", 3: "limited"}
#: Where locationd keeps each app's location permission, keyed ``i<bundle id>:``, and what its ``Authorization`` says.
LOCATION_CLIENTS = Path("Library") / "Caches" / "locationd" / "clients.plist"
LOCATION_ANSWERS = {1: "denied", 2: "granted while in use", 4: "granted always"}
#: The most permissions read: a device's own services have many; an agent wants its app's.
PERMISSIONS_MAX = 40


@dataclass(frozen=True)
class Permission:
    """One app's answer to one permission, as the simulator keeps it."""

    app: str
    service: str
    answer: str


def permissions(data_dir: Path, apps: Collection[str]) -> list[Permission]:
    """What the simulator whose data folder this is has answered for each of `apps`: what its TCC database and
    locationd keep, read without changing either. Nothing that cannot be read is said: a device that never asked
    keeps no row."""
    found: list[Permission] = []
    if not apps:
        return found
    try:
        found += _asked(data_dir, apps)
    except (OSError, sqlite3.Error):
        found = []
    with contextlib.suppress(OSError, plistlib.InvalidFileException, ValueError):
        found += _located(data_dir, apps)
    return sorted(found, key=lambda permission: (permission.app, permission.service))[:PERMISSIONS_MAX]


def answers(data_dir: Path, app: str) -> dict[str, str]:
    """What an app was answered, by permission, for whoever puts it back: raises OSError when it cannot be read, which
    is not the same as never having been asked."""
    if not data_dir.is_dir():
        raise OSError(f"the simulator keeps no data at {data_dir}")
    try:
        found = [*_asked(data_dir, [app]), *_located(data_dir, [app])]
    except (sqlite3.Error, plistlib.InvalidFileException, ValueError) as error:
        raise OSError(f"what the app may use could not be read: {error}") from error
    return {permission.service: permission.answer for permission in found}


def _asked(data_dir: Path, apps: Collection[str]) -> list[Permission]:
    database = data_dir / "Library" / "TCC" / "TCC.db"
    if not database.is_file():
        return []
    with contextlib.closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=1.0)) as db:
        rows = db.execute("SELECT service, client, auth_value FROM access").fetchall()
    return [
        Permission(str(client), TCC_SERVICES[service], TCC_ANSWERS[answer])
        for service, client, answer in rows
        if client in apps and service in TCC_SERVICES and answer in TCC_ANSWERS
    ]


def _located(data_dir: Path, apps: Collection[str]) -> list[Permission]:
    path = data_dir / LOCATION_CLIENTS
    clients = plistlib.loads(path.read_bytes()) if path.is_file() else {}
    found: list[Permission] = []
    for app in apps:
        entry = clients.get(f"i{app}:") if isinstance(clients, dict) else None
        answer = entry.get("Authorization") if isinstance(entry, dict) else None
        if answer in LOCATION_ANSWERS:
            found.append(Permission(app, "location", LOCATION_ANSWERS[answer]))
    return found
