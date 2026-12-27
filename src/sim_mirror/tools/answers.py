# SPDX-License-Identifier: Apache-2.0
"""What the tools answer with, in fields a script reads: a device, a screen and its elements, the steps played, a build
or a test run -- beside the text an agent reads, when the call asks for it (`tools.context.answer`).

Sizes and places are in points of the app's interface, as a tap's target is. A name is whole here, where a line cuts a
long one.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sim_mirror.build.coverage import Coverage, Covered
from sim_mirror.build.runner import Build
from sim_mirror.build.xcresult import BuildSummary, Issue, SuiteSummary, shown_path
from sim_mirror.connectors.base import Crop, Shot
from sim_mirror.core.actions import Acted
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.perception.snapshot import Element, Snapshot


def element_fields(element: Element) -> dict[str, Any]:
    """One element of a screen. ``ref`` is null for a heading, which is not touched by its ref; ``x`` and ``y`` are
    where a tap on it lands; ``frame`` is null where its reader did not say its edges."""
    frame = element.frame
    return {
        "ref": element.ref,
        "kind": element.kind,
        "name": element.name,
        "value": element.holding,
        "id": element.identifier or None,
        "x": round(element.x, 1),
        "y": round(element.y, 1),
        "frame": None
        if frame is None
        else {
            "x": round(frame.x, 1),
            "y": round(frame.y, 1),
            "w": round(frame.width, 1),
            "h": round(frame.height, 1),
        },
        "state": list(element.flags),
        "covered_by": element.covered,
    }


def screen_fields(snapshot: Snapshot) -> dict[str, Any]:
    """A whole screen: the app in front, its size, and every element listed."""
    width, height = snapshot.size
    return {
        "app": snapshot.app or None,
        "width_pt": width,
        "height_pt": height,
        "orientation": snapshot.orientation,
        "digest": snapshot.digest,
        "elements": [element_fields(element) for element in snapshot.elements],
        "unlisted": snapshot.unlisted,
        "modal": snapshot.modal,
        "covers": sorted(snapshot.covers),
        "notes": list(snapshot.notes),
    }


def acted_fields(acted: Acted) -> dict[str, Any]:
    """What a batch of steps did, beside the counts every answer of `sim_act` has: each step that was tried, the wait
    after them, and the screen they left."""
    waited = acted.waited
    return {
        "steps": [step.to_json() for step in acted.played],
        "wait": None if waited is None else {"met": waited.met, "said": waited.line},
        "screen": None if acted.after is None else screen_fields(acted.after),
    }


def device_fields(instance: DeviceInstance) -> dict[str, Any]:
    """The device a call acts on, as it runs now."""
    interface = instance.interface
    return {
        "udid": instance.udid,
        "name": instance.name,
        "kind": instance.kind,
        "runtime": instance.runtime,
        "state": instance.state,
        "connection": instance.connection,
        "connector": instance.connector,
        "width_pt": None if interface is None else interface.screen.width_pt,
        "height_pt": None if interface is None else interface.screen.height_pt,
        "scale": None if interface is None else interface.screen.scale,
        "orientation": instance.orientation,
        "can": sorted(capability.value for capability in instance.capabilities),
        "busy": instance.busy,
        "note": instance.live_note,
    }


def picture_fields(shot: Shot, shown: Crop, saved: Path | None = None) -> dict[str, Any]:
    """A picture of the screen: its pixels, the part it shows, and the file it was saved to."""
    return {
        "width_px": shot.width,
        "height_px": shot.height,
        "shows": {"x": shown.x, "y": shown.y, "w": shown.width, "h": shown.height},
        "saved": None if saved is None else str(saved),
    }


def build_fields(build: Build) -> dict[str, Any]:
    """What a build or a test run found: its scheme and log always, and once it ended what it says went wrong --
    ``tests`` with its counts and failures when tests ran, else ``problems`` with its errors and warnings."""
    found: dict[str, Any] = {
        "scheme": build.scheme,
        "configuration": build.configuration,
        "bundle_id": build.bundle_id,
        "app": None if build.app is None else str(build.app),
        "log": str(build.log),
        "not_launched": build.undelivered,
        "problems": None,
        "tests": None,
    }
    if isinstance(build.found, BuildSummary):
        found["problems"] = _problems(build.found, build.folder)
    elif isinstance(build.found, SuiteSummary):
        found["tests"] = _tests(build.found, build.folder)
    return found


def _issue(issue: Issue, root: Path) -> dict[str, Any]:
    return {
        "message": issue.message,
        "file": None if issue.file is None else shown_path(issue.file, root),
        "line": issue.line,
        "column": issue.column,
    }


def _problems(summary: BuildSummary, root: Path) -> dict[str, Any]:
    return {
        "error_count": summary.error_count,
        "warning_count": summary.warning_count,
        "errors": [_issue(issue, root) for issue in summary.errors],
        "warnings": [_issue(issue, root) for issue in summary.warnings],
        "seconds": summary.seconds,
    }


def _coverage(found: Coverage) -> dict[str, Any]:
    def said(covered: Covered) -> dict[str, Any]:
        return {"lines": covered.lines, "ran": covered.ran, "share": covered.share, "was": covered.was}

    return said(found.total) | {"targets": [{"name": target.name} | said(target) for target in found.targets]}


def _tests(summary: SuiteSummary, root: Path) -> dict[str, Any]:
    return {
        "passed": summary.passed_count,
        "failed": summary.failed_count,
        "skipped": summary.skipped_count,
        "expected_failures": summary.expected_failures,
        "failures": [
            {
                "test": failure.test,
                "message": failure.message,
                "file": None if failure.file is None else shown_path(failure.file, root),
                "line": failure.line,
                "attempts": failure.attempts,
            }
            for failure in summary.failures
        ],
        "flaky": [{"test": flaky.test, "attempts": flaky.attempts} for flaky in summary.flaky],
        "seconds": summary.seconds,
        "coverage": None if summary.coverage is None else _coverage(summary.coverage),
        "checked": None if summary.checked is None else list(summary.checked),
    }
