# SPDX-License-Identifier: Apache-2.0
"""What a walkthrough may need of an Android device, through adb.

* **A clean app** has nothing of its own in its folder and is asked for every permission again. Android lets nobody but
  the app into that folder, and lets others act as the app only while it can be debugged: another app is refused. What
  the app had is moved into one folder of its own beside the rest, ``.sim-mirror``, and moved back afterwards; nothing
  leaves the device. What an app wrote to shared storage stays. An app that has Android clear all its data itself clears
  what was set aside too, as it would have cleared it without a walkthrough.
* **A permission** refused is one the app may not ask for again, so no question stands in the way.
* **A language** is the app's own (Android 13 and later); the device keeps its own.
* **Pictures** are put into a folder of their own under ``Pictures``, which is deleted afterwards.

Written from what Android's tools say of themselves. None of it was played on a real device by a test.
"""

from __future__ import annotations

import logging
import re
import secrets
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import PurePosixPath
from typing import Any

from sim_mirror.core.conditions import ASIDE, ConditionRefused, Lost
from sim_mirror.platform.adb import PACKAGE, Adb, AdbError
from sim_mirror.platform.identifiers import PHONE_PREFIX

logger = logging.getLogger(__name__)

#: The Android permissions behind each word of a file.
SERVICES: Mapping[str, tuple[str, ...]] = {
    "calendar": ("READ_CALENDAR", "WRITE_CALENDAR"),
    "camera": ("CAMERA",),
    "contacts": ("READ_CONTACTS", "WRITE_CONTACTS"),
    "location": ("ACCESS_COARSE_LOCATION", "ACCESS_FINE_LOCATION"),
    "location-always": ("ACCESS_COARSE_LOCATION", "ACCESS_FINE_LOCATION", "ACCESS_BACKGROUND_LOCATION"),
    "microphone": ("RECORD_AUDIO",),
    "motion": ("ACTIVITY_RECOGNITION",),
    "notifications": ("POST_NOTIFICATIONS",),
    "photos": ("READ_MEDIA_IMAGES", "READ_MEDIA_VIDEO", "READ_EXTERNAL_STORAGE"),
}
_PREFIX = "android.permission."
_RUNTIME = re.compile(r"^\s+([\w.]+): granted=(true|false)(?:, flags=\[([^\]]*)\])?", re.ASCII)
#: What Android remembers of an answer, as ``dumpsys`` and as ``pm`` name it.
_FLAGS = {"USER_SET": "user-set", "USER_FIXED": "user-fixed"}
#: Answers that are the system's or the owner's of a managed device, and nobody else's to change.
_FIXED = frozenset({"SYSTEM_FIXED", "POLICY_FIXED"})
_LOCALES = re.compile(r"are \[([^\]]*)\]")
_TAG = re.compile(r"\A[A-Za-z0-9,_-]*\Z")
#: Where pictures are put, each time in a folder of its own.
PICTURES = "/sdcard/Pictures/sim-mirror-"
_OURS = re.compile(r"\A/sdcard/Pictures/sim-mirror-[0-9a-f]{12}\Z")
#: How long moving, copying and looking for pictures may take.
LONG_S = 120.0

#: What the scripts end with when the device has no lock to give, and when an earlier one still has it.
NO_LOCK, BUSY = 5, 6

#: What an app's own folder is given to do, in ``sh``. Nothing here follows a link, and what an app had is only moved.
#: Given back ``late``, after a program was killed, what came later is kept in ``found``: it may be a person's.
#: ``away`` says that all of it is set aside, so whatever stands in the folder came later (`platform.app_data`).
_COMMON = r"""
set -eu
umask 077
package=$1; state=${2:-}
case "$(pwd)" in */"$package") ;; *) echo "not in the folder of $package" >&2; exit 9 ;; esac
# One command at a time: one whose connection was lost goes on by itself. Told apart by a lock on the folder, which ends
# with the shell that has it, however that ends. The number is named again for shells that keep it from what they start.
command -v flock > /dev/null || { echo "the device has no flock, so nothing is moved on it" >&2; exit 5; }
exec 9< .
tries=0
until flock -n 9 9<&9; do
  tries=$((tries + 1))
  [ "$tries" -lt 10 ] || { echo "an earlier command still works in the folder of $package" >&2; exit 6; }
  sleep 1
done
kept=.sim-mirror; aside=$kept/aside; away=$kept/away; states=$kept/states
there() { [ -e "$1" ] || [ -L "$1" ]; }
each() {
  for one in "$1"/* "$1"/.[!.]* "$1"/..?*; do
    there "$one" || continue
    name=${one##*/}
    case "$name" in lib|"$kept") continue ;; esac
    "$2" "$one" "$name"
  done
}
"""
SET_ASIDE = (
    _COMMON
    + r"""
there "$aside" && { echo "what the app had is set aside already" >&2; exit 8; }
if [ -n "$state" ] && [ ! -d "$states/$state" ]; then echo "no such state" >&2; exit 7; fi
mkdir -p "$aside"
out() { mv "$1" "$aside/$2"; }
each . out
: > "$away"
into() { cp -a "$1" "./$2"; }
if [ -n "$state" ]; then each "$states/$state" into; fi
"""
)
PUT_BACK = (
    _COMMON
    + r"""
[ -d "$aside" ] || { echo nothing; exit 0; }
found=$kept/found/$(date +%s)
drop() {
  if [ "$state" = late ]; then mkdir -p "$found"; mv "$1" "$found/$2"; else rm -rf "$1"; fi
}
if there "$away"; then each . drop; rm "$away"; fi
home() {
  if there "./$2"; then drop "./$2" "$2"; fi
  mv "$1" "./$2"
}
each "$aside" home
rmdir "$aside"
rmdir "$kept" 2>/dev/null || true
if [ -d "$found" ]; then echo "$found"; fi
"""
)
KEEP = (
    _COMMON
    + r"""
rm -rf "$states/.new" "$states/.old"
mkdir -p "$states/.new"
copy() { cp -a "$1" "$states/.new/$2"; }
each . copy
if there "$states/$state"; then mv "$states/$state" "$states/.old"; fi
mv "$states/.new" "$states/$state"
rm -rf "$states/.old"
"""
)
KEPT = (
    _COMMON
    + r"""
[ -d "$states" ] || exit 0
for one in "$states"/*; do if there "$one"; then echo "${one##*/}"; fi; done
"""
)


class AndroidConditions:
    """The `ConditionTool` of an Android device."""

    cannot: Mapping[str, str] = {"push": "no tool can have a push message arrive for an Android app"}

    def __init__(self, adb: Adb, serial_of: Callable[[str], Awaitable[str]]) -> None:
        self.adb = adb
        self._serial_of = serial_of

    async def _run(self, udid: str, *command: str, timeout: float | None = None) -> str:
        return await self.adb.run(await self._serial_of(udid), command, timeout=timeout)

    def stays(self, udid: str) -> Mapping[str, str]:
        if not udid.startswith(f"{PHONE_PREFIX}-"):
            return {}
        return {
            "state": "what the app has is set aside in its own folder on the phone, so it would be lost if the app had "
            "Android clear all its data, and nobody said it may"
        }

    def service(self, name: str) -> tuple[str, ...]:
        if name not in SERVICES:
            raise ConditionRefused(f"permissions: “{name}” is not one of {', '.join(SERVICES)}")
        return tuple(_PREFIX + one for one in SERVICES[name])

    # -- what the app wrote ------------------------------------------------------------------------------------------

    async def _as_app(self, udid: str, app: str, script: str, state: str = "") -> str:
        done = await self.adb.run_as(await self._serial_of(udid), app, script, app, state, timeout=LONG_S)
        if done.code in (NO_LOCK, BUSY):
            raise ConditionRefused(f"state: {done.message}")
        if done.code != 0:
            raise AdbError(f"state: {done.message}")
        return done.text

    async def data_was(self, udid: str, app: str, state: str) -> dict[str, bool]:
        if not PACKAGE.match(app):
            raise ConditionRefused(f"state: “{app}” is no Android app")
        try:
            kept = (await self._as_app(udid, app, KEPT)).splitlines()
        except AdbError as error:
            raise ConditionRefused(
                f"{error}. Only an app that is installed and can be debugged can be made clean and put back"
            ) from error
        if state and state not in kept:
            raise ConditionRefused(
                f"state: none named “{state}” was kept for {app} on this device. Kept: {', '.join(kept) or 'none'}"
            )
        return {ASIDE: False}

    async def _put_back(self, udid: str, app: str, *, late: bool) -> bool:
        """Whether there was anything to put back. What was written since is said where it is kept."""
        said = (await self._as_app(udid, app, PUT_BACK, "late" if late else "")).strip()
        if said.startswith(".sim-mirror/found/"):
            logger.warning("what %s wrote since is kept in %s of its folder on %s", app, said, udid)
        return said != "nothing"

    async def set_data(self, udid: str, app: str, state: str, was: Any) -> None:
        # Of a program that was killed and wrote it down elsewhere: that is what the app had.
        await self._put_back(udid, app, late=True)
        await self._as_app(udid, app, SET_ASIDE, state)

    async def data_back(self, udid: str, app: str, was: Any, *, late: bool) -> None:
        if not await self._put_back(udid, app, late=late) and was[ASIDE]:
            raise Lost(
                f"state: nothing of what {app} had is set aside any more: it is back already, or the app was removed "
                "or its data cleared"
            )

    async def keep_data(self, udid: str, app: str, state: str) -> None:
        await self._put_back(udid, app, late=True)
        await self._as_app(udid, app, KEEP, state)

    # -- what it may use ---------------------------------------------------------------------------------------------

    async def _asked(self, udid: str, app: str) -> dict[str, tuple[bool, list[str]]]:
        """What an app may ask for while it runs, whether it has it, and what Android remembers of the answer."""
        lines = iter((await self._run(udid, "dumpsys", "package", app)).splitlines())
        found: dict[str, tuple[bool, list[str]]] = {}
        for line in lines:
            if line.strip() != "runtime permissions:":
                continue
            for said in lines:
                match = _RUNTIME.match(said)
                if match is None:
                    return found
                flags = [flag.strip() for flag in (match[3] or "").split("|") if flag.strip()]
                found[match[1]] = match[2] == "true", flags
        return found

    async def permissions_was(
        self, udid: str, app: str, wanted: Mapping[str, str], *, clean: bool
    ) -> dict[str, list[Any]]:
        now = await self._asked(udid, app)
        names: list[str] = []
        for word in wanted:
            its = [name for name in self.service(word) if name in now]
            if not its:
                raise ConditionRefused(f"permissions: {app} never asks for {word}, or is not installed")
            names += its
        if fixed := [name for name in names if _FIXED & set(now[name][1])]:
            raise ConditionRefused(f"permissions: {fixed[0]} is fixed by the device, for every app")
        if clean:
            names += [name for name, (_, flags) in now.items() if not _FIXED & set(flags)]
        if once := [name for name in names if now[name][0] and "ONE_TIME" in now[name][1]]:
            raise ConditionRefused(f"permissions: {once[0]} was allowed only this time, which no tool could give back")
        return {
            name: [now[name][0], *(flag for flag in _FLAGS if flag in now[name][1])] for name in dict.fromkeys(names)
        }

    async def set_permissions(
        self, udid: str, app: str, wanted: Mapping[str, str], was: Mapping[str, Sequence[Any]]
    ) -> None:
        for name, (granted, *flags) in was.items():
            await self._answer(udid, app, name, False if granted else None, [], flags)
        for word, answer in wanted.items():
            for name in self.service(word):
                if name in was:
                    allowed = answer == "allow"
                    await self._answer(udid, app, name, allowed, ["USER_SET"] if allowed else list(_FLAGS), [])

    async def permissions_back(self, udid: str, app: str, was: Mapping[str, Sequence[Any]]) -> None:
        failed: AdbError | None = None
        for name, (granted, *flags) in was.items():
            without = [flag for flag in _FLAGS if flag not in flags]
            try:
                await self._answer(udid, app, name, bool(granted), flags, without)
            except AdbError as error:
                # One that fails holds none of the others.
                failed = failed or error
        if failed is not None:
            raise failed

    async def _answer(
        self, udid: str, app: str, name: str, granted: bool | None, flags: Sequence[str], without: Sequence[str]
    ) -> None:
        if granted is not None:
            await self._run(udid, "pm", "grant" if granted else "revoke", app, name)
        for action, which in (("clear-permission-flags", without), ("set-permission-flags", flags)):
            if which:
                await self._run(udid, "pm", action, app, name, *(_FLAGS[flag] for flag in which))

    # -- its language ------------------------------------------------------------------------------------------------

    async def region_language(self, udid: str, app: str) -> str:
        said = (await self.locale_was(udid, app)) or (
            await self._run(udid, "settings", "get", "system", "system_locales")
        ).strip()
        return "" if said == "null" else _without_region(said.split(",")[0])

    async def locale_was(self, udid: str, app: str) -> str:
        found = _LOCALES.search(await self._run(udid, "cmd", "locale", "get-app-locales", app))
        if found is None or not _TAG.match(found[1]):
            raise ConditionRefused(f"language: nobody can tell which {app} has now")
        return found[1]

    async def set_locale(self, udid: str, app: str, language: str, region: str) -> None:
        await self.locale_back(udid, app, f"{_without_region(language)}-{region}" if region else language)

    async def locale_back(self, udid: str, app: str, was: str) -> None:
        await self._run(udid, "cmd", "locale", "set-app-locales", app, "--user", "current", "--locales", was)

    # -- pictures ----------------------------------------------------------------------------------------------------

    async def photos_was(self, udid: str) -> str:
        return PICTURES + secrets.token_hex(6)

    async def set_photos(self, udid: str, pictures: Sequence[tuple[str, bytes]], was: str) -> None:
        serial = await self._serial_of(udid)
        for at, (name, picture) in enumerate(pictures):
            await self.adb.push(serial, picture, f"{_ours(was)}/{at}{PurePosixPath(name).suffix}")
        await self._look_for_pictures(udid)

    async def photos_back(self, udid: str, was: str) -> None:
        await self._run(udid, "rm", "-rf", _ours(was))
        await self._look_for_pictures(udid)

    async def _look_for_pictures(self, udid: str) -> None:
        call = ("content", "call", "--uri", "content://media", "--method", "scan_volume", "--arg", "external_primary")
        await self._run(udid, *call, timeout=LONG_S)

    async def push(self, udid: str, app: str, payload: bytes) -> None:
        raise ConditionRefused(f"push: {self.cannot['push']}")


def _ours(folder: str) -> str:
    """A folder of pictures this made, and no other: it is deleted with all that is in it."""
    if not _OURS.match(folder):
        raise ConditionRefused(f"photos: {folder!r} is not a folder this made")
    return folder


def _without_region(tag: str) -> str:
    """A language without its region: ``pt-BR`` is ``pt``, ``zh-Hant-TW`` is ``zh-Hant``."""
    first, *more = tag.split("-")
    return "-".join([first, *(part for part in more if len(part) == 4 and part.isalpha())])
