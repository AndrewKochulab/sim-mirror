# SPDX-License-Identifier: Apache-2.0
"""Crash reports a simulator's apps leave on this Mac.

An app that crashes on a simulator is reported by the Mac's own crash reporter, into the Mac's diagnostic reports
folder (``~/Library/Logs/DiagnosticReports``) as an ``.ips`` file: a first line of JSON naming the app -- its
``bundleID``, ``app_name`` and ``timestamp``, and its ``platform`` a simulator's (`SIMULATED_PLATFORMS`), or
``is_simulated`` set for a system process -- then the report itself, also JSON, whose
``exception`` says how it ended. `new_reports` reads only those first lines, and the exception, of the files written
since a moment, never the stack: a timeline says that a crash happened and where its report is, not what is in it.

``SIM_MIRROR_CRASH_REPORTS_DIR`` moves the folder, which is how tests keep away from the Mac's real one.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

CRASH_REPORTS_DIR_ENV = "SIM_MIRROR_CRASH_REPORTS_DIR"
#: The most reports looked at in one call, newest first: a crash loop writes many, and one says enough.
REPORTS_MAX = 20
#: Mach-O platform numbers of the simulators: iOS, tvOS, watchOS, visionOS.
SIMULATED_PLATFORMS = frozenset({7, 8, 9, 12})
#: The most bytes read of a report to find how it ended.
HEAD_MAX = 64_000


@dataclass(frozen=True)
class CrashReport:
    """One crash report: when it was written, on this Mac's clock, the app it is for, how it ended, and where it is."""

    at: float
    app: str
    ended: str
    path: Path


def reports_dir(env: Mapping[str, str], home: Path | None = None) -> Path:
    raw = env.get(CRASH_REPORTS_DIR_ENV, "").strip()
    if raw:
        return Path(raw).expanduser()
    return (home if home is not None else Path.home()) / "Library" / "Logs" / "DiagnosticReports"


def new_reports(folder: Path, since: float, bundle_id: str | None, *, most: int = REPORTS_MAX) -> list[CrashReport]:
    """The simulated apps' crash reports written in `folder` since `since` -- `bundle_id`'s only, when it names one --
    oldest first; at most the `most` newest files are looked at."""
    try:
        found = [(path.stat().st_mtime, path) for path in folder.glob("*.ips")]
    except OSError:
        return []
    recent = sorted((entry for entry in found if entry[0] >= since), reverse=True)[:most]
    reports = [report for at, path in recent if (report := _read(path, at, bundle_id)) is not None]
    return sorted(reports, key=lambda report: report.at)


def _read(path: Path, at: float, bundle_id: str | None) -> CrashReport | None:
    try:
        with path.open("rb") as file:
            head = file.read(HEAD_MAX)
    except OSError:
        return None
    first, _, rest = head.partition(b"\n")
    try:
        header = json.loads(first)
    except ValueError:
        return None
    if not isinstance(header, dict) or not (
        header.get("is_simulated") or header.get("platform") in SIMULATED_PLATFORMS
    ):
        return None
    app = str(header.get("bundleID") or header.get("app_name") or "")
    if bundle_id is not None and app != bundle_id:
        return None
    return CrashReport(at, app, _ended(rest), path)


def _ended(body: bytes) -> str:
    """How a report says its app ended -- ``EXC_CRASH (SIGABRT)`` -- or that it does not say, from what was read."""
    try:
        report = json.loads(body)
    except ValueError:
        return "a crash"
    exception = report.get("exception") if isinstance(report, dict) else None
    if not isinstance(exception, dict) or not exception.get("type"):
        return "a crash"
    signal = exception.get("signal")
    return f"{exception['type']}{f' ({signal})' if signal else ''}"
