# SPDX-License-Identifier: Apache-2.0
"""What a walkthrough may need of a simulator, through simctl and the simulator's own folder on the Mac.

* **A clean app** has nothing of its own in its folder, nor in those it shares with no other app that is installed, and
  is asked for every permission again. What iOS keeps through a new installation too stays: the keychain, and a folder
  another app shares. So does its answer about notifications, which no tool can read or give.
* **A permission** is given and taken by ``simctl privacy``. What it was is read from the simulator's own records.
* **Pictures** and a **push message** stay: no tool takes them back.

Written from what simctl and iOS say of themselves. None of it was played on a real simulator by a test.
"""

from __future__ import annotations

import asyncio
import os
import plistlib
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from sim_mirror.core.conditions import ConditionRefused
from sim_mirror.platform.app_data import FRESH, Shelf
from sim_mirror.platform.device_data import answers, device_data_dir, installed_apps
from sim_mirror.platform.simctl import PRIVACY_SERVICES, Simctl, SimctlError

#: What puts back each answer: the action, and the permission where it goes by another name.
_ANSWERED: Mapping[tuple[str, str], tuple[str, str]] = {
    ("contacts", "limited"): ("grant", "contacts-limited"),
    ("location", "granted while in use"): ("grant", "location"),
    ("location", "granted always"): ("grant", "location-always"),
}
#: The folder of what an app wrote itself, beside those of its groups.
OWN = "data"


class SimulatorConditions:
    """The `ConditionTool` of a simulator."""

    cannot: Mapping[str, str] = {}

    def __init__(self, simctl: Simctl) -> None:
        self.simctl = simctl

    def stays(self, udid: str) -> Mapping[str, str]:
        why = "no tool can take it back from a simulator afterwards, and nobody said it may stay"
        return {"photos": why, "push": why}

    def service(self, name: str) -> str:
        if name == "notifications":
            raise ConditionRefused("permissions: no tool can answer for notifications on a simulator")
        if name not in PRIVACY_SERVICES:
            raise ConditionRefused(f"permissions: “{name}” is not one of {', '.join(PRIVACY_SERVICES)}")
        return name

    # -- what the app wrote ------------------------------------------------------------------------------------------

    async def _shelves(self, udid: str, app: str, only: Sequence[str] | None = None) -> dict[str, Shelf]:
        """The shelf of each of an app's folders: its own first, then its groups' -- those in `only`, where it is
        said."""
        home = await self.simctl.app_data(udid, app)
        if home is None:
            raise ConditionRefused(f"state: {app} is not installed on the simulator")
        folders = {OWN: home}
        if only is None or set(only) - {OWN}:
            groups = await self.simctl.app_groups(udid, app)
            folders |= {group: folder for group, folder in groups.items() if only is None or group in only}
        data_dir = device_data_dir(udid, env=os.environ)
        return {
            name: Shelf(data_dir, app, name, folder, fresh=FRESH if name == OWN else ())
            for name, folder in folders.items()
        }

    async def _its_own(self, udid: str, app: str) -> list[str]:
        """An app's folders that no other installed app uses."""
        shelves = await self._shelves(udid, app)
        if len(shelves) > 1:
            for other in await asyncio.to_thread(_bundle_ids, device_data_dir(udid, env=os.environ)):
                if other != app:
                    for group in await self.simctl.app_groups(udid, other):
                        shelves.pop(group, None)
        return list(shelves)

    async def data_was(self, udid: str, app: str, state: str) -> list[str]:
        own = await self._its_own(udid, app)
        shelf = (await self._shelves(udid, app, [OWN]))[OWN]
        if state and state not in shelf.kept():
            kept = ", ".join(shelf.kept()) or "none"
            raise ConditionRefused(f"state: none named “{state}” was kept for {app} on this simulator. Kept: {kept}")
        return own

    async def set_data(self, udid: str, app: str, state: str, was: Sequence[str]) -> None:
        # What its settings say is written to their files before those are moved: a job that is stopped writes it.
        await self.simctl.forget_settings(udid)
        for shelf in (await self._shelves(udid, app, was)).values():
            # Of a program that was killed and wrote it down elsewhere: that is what the app had.
            await asyncio.to_thread(shelf.put_back, late=True)
            await asyncio.to_thread(shelf.set_aside, state)
        await self.simctl.forget_settings(udid)

    async def data_back(self, udid: str, app: str, was: Sequence[str], *, late: bool) -> None:
        shelves = await self._shelves(udid, app, was)
        await self.simctl.forget_settings(udid)
        for shelf in shelves.values():
            await asyncio.to_thread(shelf.put_back, late=late)
        await self.simctl.forget_settings(udid)
        gone = sorted(set(was) - set(shelves))
        if gone:
            raise ConditionRefused(f"state: {app} has no folder {', '.join(gone)} any more")

    async def keep_data(self, udid: str, app: str, state: str) -> None:
        # What its settings say is written to their files first.
        await self.simctl.forget_settings(udid)
        for shelf in (await self._shelves(udid, app, await self._its_own(udid, app))).values():
            await asyncio.to_thread(shelf.put_back, late=True)
            await asyncio.to_thread(shelf.keep, state)

    # -- what it may use ---------------------------------------------------------------------------------------------

    async def _answers(self, udid: str, app: str) -> dict[str, str]:
        return await asyncio.to_thread(answers, device_data_dir(udid, env=os.environ), app)

    async def permissions_was(
        self, udid: str, app: str, wanted: Mapping[str, str], *, clean: bool
    ) -> dict[str, str | None]:
        now = await self._answers(udid, app)
        was: dict[str, str | None] = {_kept_as(service): now.get(_kept_as(service)) for service in wanted}
        if clean:
            was |= now
        for service, answer in was.items():
            if answer == "limited" and (service, answer) not in _ANSWERED:
                raise ConditionRefused(
                    f"permissions: the app may use some of the {service}, which no tool could give back to it"
                )
        return was

    async def set_permissions(
        self, udid: str, app: str, wanted: Mapping[str, str], was: Mapping[str, str | None]
    ) -> None:
        for service, answer in was.items():
            if answer is not None:
                await self.simctl.privacy(udid, "reset", service, app)
        for service, answer in wanted.items():
            await self.simctl.privacy(udid, "grant" if answer == "allow" else "revoke", service, app)

    async def permissions_back(self, udid: str, app: str, was: Mapping[str, str | None]) -> None:
        failed: SimctlError | None = None
        for service, answer in was.items():
            usual = ("reset" if answer is None else "revoke" if answer == "denied" else "grant", service)
            action, name = _ANSWERED.get((service, answer or ""), usual)
            try:
                await self.simctl.privacy(udid, action, name, app)
            except SimctlError as error:
                # One that fails holds none of the others.
                failed = failed or error
        if failed is not None:
            raise failed

    # -- its language ------------------------------------------------------------------------------------------------

    async def region_language(self, udid: str, app: str) -> str:
        said = await self.simctl.default(udid, "NSGlobalDomain", "AppleLocale") or ""
        return said.partition("@")[0].partition("_")[0]

    async def locale_was(self, udid: str, app: str) -> None:
        return None

    async def set_locale(self, udid: str, app: str, language: str, region: str) -> None:
        raise ConditionRefused("language: a simulator's app is given one as it starts")

    async def locale_back(self, udid: str, app: str, was: Any) -> None:
        return None

    # -- what stays --------------------------------------------------------------------------------------------------

    async def photos_was(self, udid: str) -> None:
        return None

    async def set_photos(self, udid: str, pictures: Sequence[tuple[str, bytes]], was: Any) -> None:
        with tempfile.TemporaryDirectory(prefix="sim-mirror-photos-") as folder:
            paths = [Path(folder) / f"{at}{PurePosixPath(name).suffix}" for at, (name, _) in enumerate(pictures)]
            for path, (_, picture) in zip(paths, pictures, strict=True):
                path.write_bytes(picture)
            await self.simctl.add_media(udid, [str(path) for path in paths])

    async def photos_back(self, udid: str, was: Any) -> None:
        return None

    async def push(self, udid: str, app: str, payload: bytes) -> None:
        await self.simctl.push(udid, app, payload)


def _kept_as(service: str) -> str:
    """The permission a simulator keeps an answer under, where simctl has two names for one."""
    return {"location-always": "location", "contacts-limited": "contacts"}.get(service, service)


def _bundle_ids(data_dir: Path) -> list[str]:
    found: list[str] = []
    for bundle in installed_apps(data_dir):
        try:
            said = plistlib.loads((bundle / "Info.plist").read_bytes()).get("CFBundleIdentifier")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(said, str):
            found.append(said)
    return found
