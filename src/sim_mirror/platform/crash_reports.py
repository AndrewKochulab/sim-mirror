# SPDX-License-Identifier: Apache-2.0
"""Crash reports a simulator's apps leave on this Mac.

An app that crashes on a simulator is reported by the Mac's own crash reporter, into the Mac's diagnostic reports
folder (``~/Library/Logs/DiagnosticReports``) as an ``.ips`` file: a first line of JSON naming the app -- its
``bundleID``, ``app_name`` and ``timestamp``, and its ``platform`` a simulator's (`SIMULATED_PLATFORMS`), or
``is_simulated`` set for a system process -- then the report itself, also JSON, whose
``exception`` says how it ended, and whose ``coalitionName`` and ``procPath`` say which simulator it ran on.
`new_reports` reads only those of the files written since a moment, never the stack: a timeline says that a crash
happened and where its report is, not what is in it. The folder is the whole Mac's, so who asks about one simulator
names it, and is told of no other's apps.

``SIM_MIRROR_CRASH_REPORTS_DIR`` moves the folder, which is how tests keep away from the Mac's real one.
"""

from __future__ import annotations

import itertools
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

CRASH_REPORTS_DIR_ENV = "SIM_MIRROR_CRASH_REPORTS_DIR"
#: The most reports answered, newest first: a crash loop writes many, and one says enough.
REPORTS_MAX = 20
#: The most files looked at in one call, newest first, to find them: the folder is the whole Mac's, and another
#: simulator's crash loop must not hide this one's crash.
LOOKED_MAX = 6000
#: Mach-O platform numbers of the simulators: iOS, tvOS, watchOS, visionOS.
SIMULATED_PLATFORMS = frozenset({7, 8, 9, 12})
#: The most bytes read of a report to find how it ended and where it ran.
HEAD_MAX = 1_000_000
_UDID = rb"([0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12})"
#: Where a report names its simulator: the group its processes run in, or else the folder its app ran from. Apple writes
#: a path's slashes escaped, and keeps the copies of a simulator that tests run on side by side in a folder of their
#: own, ``XCTestDevices``.
_RAN_ON = (
    re.compile(rb'"coalitionName"\s*:\s*"com\.apple\.CoreSimulator\.SimDevice\.' + _UDID + rb'"'),
    re.compile(rb'"procPath"\s*:\s*"[^"]*/(?:XCTest)?Devices\\?/' + _UDID + rb"\\?/"),
)


@dataclass(frozen=True)
class CrashReport:
    """One crash report: when it was written, on this Mac's clock, the app it is for, how it ended, where it is, and
    the simulator it says the app ran on, "" when it does not say."""

    at: float
    app: str
    ended: str
    path: Path
    udid: str = ""


def reports_dir(env: Mapping[str, str], home: Path | None = None) -> Path:
    raw = env.get(CRASH_REPORTS_DIR_ENV, "").strip()
    if raw:
        return Path(raw).expanduser()
    return (home if home is not None else Path.home()) / "Library" / "Logs" / "DiagnosticReports"


def new_reports(
    folder: Path,
    since: float,
    bundle_id: str | None,
    *,
    most: int = REPORTS_MAX,
    udid: str | None = None,
    unsaid: bool = False,
) -> list[CrashReport]:
    """The simulated apps' crash reports written in `folder` since `since` -- `bundle_id`'s only, when it names one,
    and the simulator `udid`'s only, with those that do not say theirs when `unsaid` -- oldest first; the `most`
    newest of those, found among the `LOOKED_MAX` newest files."""
    try:
        found = [(path.stat().st_mtime, path) for path in folder.glob("*.ips")]
    except OSError:
        return []
    recent = sorted((entry for entry in found if entry[0] >= since), reverse=True)[:LOOKED_MAX]
    asked = (report for at, path in recent if (report := _read(path, at, bundle_id)) is not None)
    if udid is not None:
        asked = (report for report in asked if report.udid == udid.upper() or (unsaid and not report.udid))
    return sorted(itertools.islice(asked, most), key=lambda report: report.at)


def _read(path: Path, at: float, bundle_id: str | None) -> CrashReport | None:
    try:
        with path.open("rb") as file:
            app = _app(file.readline(HEAD_MAX))
            if app is None or (bundle_id is not None and app != bundle_id):
                return None
            rest = file.read(HEAD_MAX)
    except OSError:
        return None
    return CrashReport(at, app, _ended(rest), path, _ran_on(rest))


def _app(first: bytes) -> str | None:
    """The simulated app a report's first line says it is for; None when it is no simulated app's report."""
    try:
        header = json.loads(first)
    except (RecursionError, ValueError):
        return None
    if not isinstance(header, dict) or not (
        header.get("is_simulated") or header.get("platform") in SIMULATED_PLATFORMS
    ):
        return None
    return str(header.get("bundleID") or header.get("app_name") or "")


def _ran_on(body: bytes) -> str:
    """The UDID of the simulator a report says its app ran on, or "" when it does not say."""
    named = next((there for pattern in _RAN_ON if (there := pattern.search(body)) is not None), None)
    return named[1].decode("ascii").upper() if named is not None else ""


def _ended(body: bytes) -> str:
    """How a report says its app ended -- ``EXC_CRASH (SIGABRT)`` -- or that it does not say, from what was read."""
    try:
        report = json.loads(body)
    except (RecursionError, ValueError):
        return "a crash"
    exception = report.get("exception") if isinstance(report, dict) else None
    if not isinstance(exception, dict) or not exception.get("type"):
        return "a crash"
    signal = exception.get("signal")
    return f"{exception['type']}{f' ({signal})' if signal else ''}"
