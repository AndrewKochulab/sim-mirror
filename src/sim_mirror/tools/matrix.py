# SPDX-License-Identifier: Apache-2.0
"""`sim_matrix`: the same steps and the same picture across every combination of settings that change how a screen is
drawn -- orientation, text size, light or dark, increased contrast, reduce motion, and several devices -- so the one
combination where a screen breaks is found in one call rather than by luck.

Each **cell** is one combination. The cells run devices first, then orientation, text size, appearance, contrast and
reduce motion, nested in that order, so a setting changes only when it must. In each cell the settings are made, the
app is relaunched when asked, the steps are played (as `sim_act` takes them), the wait is waited (the screen settling,
by default), the screen is read once -- its snapshot digest says whether what it says changed -- and a picture is
taken, of the screen or a region of it. Each cell's picture is compared with the base cell's (`perception.compare`):
how much of it differs, or that it cannot be compared because its shape differs (another orientation).

**Every setting is put back** when the sweep ends -- however it ends: a failed step, a setting the device refuses, the
time running out, an error -- to what the device had before the sweep, read first. A setting the device cannot read
before (reduce motion on a simulator, which simctl cannot set either) is said, and so is anything that could not be
put back. The change ledger (`core.device_changes`) also remembers a real device's settings, so a daemon that ends in
the middle still puts them back when it next starts.

The sweep is bounded: at most `CELLS_MAX` cells, each axis at most its own number of values, and ``max_s`` seconds in
all; cells that do not start in time are skipped and said. A step that fails marks its cell and the sweep goes on; a
setting the device refuses ends the sweep, since every later cell would need it.

The evidence -- each cell's picture, a contact sheet of them all and the report as JSON -- is kept in a folder of its
own in the recording folder's ``matrix`` folder, for its owner alone; the newest ``recording.keep`` sweeps are kept.

Each cell can be checked further by a `CellCheck` -- a seam for checks that read the screen as it is in every cell --
whose answers join the cell's report under their name. ``audit: true`` adds `AuditCheck`: `sim_audit`'s native and web
checks of the screen as each cell left it, counted by severity and kind, the first few listed. Findings are reported,
never a failed cell: a sweep says where a layout breaks, and the cells say how.
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import json
import re
import shutil
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from sim_mirror.connectors.base import Capability
from sim_mirror.core.actions import ActionError
from sim_mirror.core.control import DisplayState
from sim_mirror.core.device_changes import Changes
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.recordings import RecordingRefused, default_folder, label_slug, recording_stem
from sim_mirror.core.refusals import ObserveGuard
from sim_mirror.perception.compare import SHAPE_SLACK, PictureUnreadable, compare
from sim_mirror.perception.matrix_sheet import Tile, matrix_sheet
from sim_mirror.perception.orientation import Orientation
from sim_mirror.perception.wait import parse_wait
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.platform.simctl import CONTENT_SIZES
from sim_mirror.storage.private import ensure_private_dir, write_atomic
from sim_mirror.tools.audit import SEVERITIES, audit
from sim_mirror.tools.context import ToolContext, flag_arg, make_tool, ready_device, require, whole_arg
from sim_mirror.tools.results import Result, ToolRefused, text
from sim_mirror.tools.schemas import (
    MATRIX_AXIS_MAX,
    MATRIX_CELLS_MAX,
    MATRIX_DEVICES_MAX,
    MATRIX_MAX_S,
    MATRIX_WIDTH,
    ROTATIONS,
)
from sim_mirror.validation import Invalid

#: Where a sweep's evidence is kept, inside the recording folder.
EVIDENCE = "matrix"
DEFAULT_WAIT = {"settle_ms": 500}
DEFAULT_WIDTH = 300
DEFAULT_MAX_S = 300
#: The axes in the order they nest, outermost first, after devices.
AXES = ("orientation", "text_size", "appearance", "contrast", "reduce_motion")
#: How each axis is said in a cell's name.
_SWITCHES = {"contrast": ("contrast on", "contrast off"), "reduce_motion": ("reduce motion on", "reduce motion off")}
_BUNDLE_ID = re.compile(r"^[A-Za-z0-9._-]{1,255}$")


class CellCheck(Protocol):
    """A check run in every cell once its picture is taken; its answer joins the cell's report under `name`."""

    name: str

    async def check(self, ctx: ToolContext, instance: DeviceInstance) -> dict[str, Any]: ...


#: How many of a cell's audit findings its report lists, beyond their counts.
AUDIT_LISTED = 5
#: The most findings one cell's audit reads.
AUDIT_MOST = 50


class AuditCheck:
    """`sim_audit` in every cell (``audit: true``): its findings counted by severity and kind, the first few listed."""

    name = "audit"

    async def check(self, ctx: ToolContext, instance: DeviceInstance) -> dict[str, Any]:
        audited = await audit(ctx, instance, most=AUDIT_MOST)
        kinds: dict[str, int] = {}
        for finding in audited.findings:
            kinds[finding.kind] = kinds.get(finding.kind, 0) + 1
        return {
            "line": audited.head(),
            **audited.counts(),
            "kinds": kinds,
            "listed": [finding.line(number) for number, finding in enumerate(audited.findings[:AUDIT_LISTED], 1)],
            "notes": audited.notes,
        }


#: The checks every sweep runs in each cell. None yet: a seam for a check that reads the screen as it is.
CELL_CHECKS: tuple[CellCheck, ...] = ()
#: The checks a sweep runs in each cell when its argument of the same name is true.
OPTIONAL_CHECKS: dict[str, CellCheck] = {"audit": AuditCheck()}


@dataclass(frozen=True)
class Cell:
    """One combination of settings, on one device; the device is None for the agent's own."""

    number: int
    device: str | None
    settings: dict[str, Any]

    def name(self, device_name: str = "") -> str:
        words = [_said(axis, value) for axis, value in self.settings.items()]
        if device_name:
            words.insert(0, device_name)
        return ", ".join(words) or "as it is"


def _said(axis: str, value: Any) -> str:
    if axis in _SWITCHES:
        on, off = _SWITCHES[axis]
        return on if value else off
    return str(value)


@dataclass
class Outcome:
    """What became of one cell."""

    cell: Cell
    device_name: str = ""
    steps: str | None = None
    failed: bool = False
    skipped: str | None = None
    digest: str | None = None
    elements: int = 0
    jpeg: bytes | None = None
    size_pt: tuple[float, float] | None = None
    screenshot: str | None = None
    diff_pct: float | None = None
    #: The cell its picture was compared with: the base, or the first before it of its shape.
    diff_with: int | None = None
    diff_note: str | None = None
    waited: str | None = None
    checks: dict[str, Any] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.cell.name(self.device_name if self.cell.device is not None else "")

    def to_json(self) -> dict[str, Any]:
        return {
            "cell": self.cell.number,
            "name": self.name,
            "device": self.cell.device,
            "settings": self.cell.settings,
            "steps": self.steps,
            "failed": self.failed,
            "skipped": self.skipped,
            "wait": self.waited,
            "digest": self.digest,
            "elements": self.elements,
            "size_pt": list(self.size_pt) if self.size_pt is not None else None,
            "screenshot": self.screenshot,
            "diff_pct": None if self.diff_pct is None else round(self.diff_pct, 2),
            "diff_with": self.diff_with,
            "diff_note": self.diff_note,
            "checks": self.checks,
        }


class _Ended(Exception):
    """A setting the device refused: every later cell would need it, so the sweep ends."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _values(args: Mapping[str, Any], axis: str) -> list[Any] | None:
    given = args.get(axis)
    if given is None:
        return None
    allowed: Sequence[Any] = {
        "orientation": ROTATIONS,
        "text_size": CONTENT_SIZES,
        "appearance": ("light", "dark"),
        "contrast": (False, True),
        "reduce_motion": (False, True),
    }[axis]
    if (
        not isinstance(given, list)
        or not 1 <= len(given) <= MATRIX_AXIS_MAX
        or any(isinstance(value, bool) != isinstance(allowed[0], bool) or value not in allowed for value in given)
        or len(set(given)) != len(given)
    ):
        shown = ", ".join(json.dumps(value) for value in allowed)
        raise ToolRefused(f"{axis} lists 1 to {MATRIX_AXIS_MAX} different values of: {shown}")
    return list(given)


def plan(args: Mapping[str, Any]) -> list[Cell]:
    """Every cell, in the order they run. Refused when an axis is malformed or there are more than `CELLS_MAX`."""
    devices = args.get("devices")
    if devices is not None and (
        not isinstance(devices, list)
        or not 1 <= len(devices) <= MATRIX_DEVICES_MAX
        or any(not isinstance(udid, str) or not udid or len(udid) > 64 for udid in devices)
        or len(set(devices)) != len(devices)
    ):
        raise ToolRefused(f"devices lists 1 to {MATRIX_DEVICES_MAX} different device UDIDs, as sim_device list says")
    swept = {axis: values for axis in AXES if (values := _values(args, axis)) is not None}
    if not swept and devices is None:
        raise ToolRefused(
            "name at least one axis to sweep: orientation, text_size, appearance, contrast, reduce_motion or devices, "
            'e.g. {"orientation": ["portrait", "landscape_left"], "appearance": ["light", "dark"]}'
        )
    combinations = list(itertools.product(*swept.values()))
    total = len(combinations) * (len(devices) if devices else 1)
    if total > MATRIX_CELLS_MAX:
        raise ToolRefused(f"that is {total} cells; a sweep runs at most {MATRIX_CELLS_MAX}: sweep fewer values")
    cells: list[Cell] = []
    for device in devices or [None]:
        for combination in combinations:
            cells.append(Cell(len(cells) + 1, device, dict(zip(swept, combination, strict=True))))
    return cells


def _relaunch_arg(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _BUNDLE_ID.match(value):
        raise ToolRefused("relaunch is the bundle id of the app to start fresh in every cell")
    return value


def _wait_arg(value: object) -> dict[str, Any]:
    spec = DEFAULT_WAIT if value is None else value
    try:
        parse_wait(spec)
    except Invalid as exc:
        raise ToolRefused(f"nothing was played: the wait is refused: {exc}") from None
    assert isinstance(spec, dict)
    return spec


@dataclass
class _Sweep:
    """One sweep's arguments, checked."""

    cells: list[Cell]
    steps: Any
    wait: dict[str, Any]
    relaunch: str | None
    region: Any
    width: int
    base: int
    max_s: int
    label: str
    return_image: bool
    guard: ObserveGuard | None
    allow_stale: bool


def _sweep(args: Mapping[str, Any], ctx: ToolContext) -> _Sweep:
    if ctx.caller.person and args.get("devices") is not None:
        # Each device has its own guards -- who works on it, what runs on it -- and a person's call passed one's.
        raise ToolRefused("a person's check is of one device: ask for each by itself, without devices")
    cells = plan(args)
    base = whole_arg(args.get("base"), 1, (1, len(cells)), "base")
    try:
        label = label_slug(args.get("label"))
    except RecordingRefused as exc:
        raise ToolRefused(str(exc)) from None
    return _Sweep(
        cells=cells,
        steps=args.get("steps"),
        wait=_wait_arg(args.get("wait")),
        relaunch=_relaunch_arg(args.get("relaunch")),
        region=args.get("region"),
        width=whole_arg(args.get("width"), DEFAULT_WIDTH, MATRIX_WIDTH, "width"),
        base=base,
        max_s=whole_arg(args.get("max_s"), DEFAULT_MAX_S, MATRIX_MAX_S, "max_s"),
        label=label,
        return_image=flag_arg(args.get("return_image"), "return_image"),
        guard=ObserveGuard.of(
            ctx.config.agent_observe,
            ctx.config.agent_observe_words,
            confirmed=flag_arg(args.get("confirm"), "confirm"),
            languages=ctx.config.agent_observe_languages,
        ),
        allow_stale=flag_arg(args.get("allow_stale"), "allow_stale"),
    )


def make_run(checks: Sequence[CellCheck]) -> Callable[[dict[str, Any], ToolContext], Awaitable[Result]]:
    async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
        return await _run(args, ctx, checks)

    return run


async def _run(args: dict[str, Any], ctx: ToolContext, checks: Sequence[CellCheck]) -> Result:
    sweep = _sweep(args, ctx)
    checks = [*checks, *(check for name, check in OPTIONAL_CHECKS.items() if flag_arg(args.get(name), name))]
    began = ctx.clock()
    outcomes: list[Outcome] = []
    restored: list[str] = []
    unrestored = 0
    ended: str | None = None
    for device, cells in itertools.groupby(sweep.cells, key=lambda cell: cell.device):
        group = list(cells)
        instance = await _device(ctx, device)
        _require(ctx, instance, sweep, group)
        said, ended = await _on_device(ctx, instance, sweep, group, outcomes, began, checks)
        unrestored += sum(1 for line in said if line.startswith("could not"))
        restored += [f"{instance.name}: {line}" for line in said] if device is not None else said
        if ended is not None:
            break
    for cell in sweep.cells[len(outcomes) :]:
        outcomes.append(Outcome(cell, skipped=ended or "not started"))
    await asyncio.to_thread(_diffs, outcomes, sweep.base)
    report: dict[str, Any] = {
        "cells": [],
        "base": sweep.base,
        "duration_s": round(ctx.clock() - began, 1),
        "limits": {"cells": MATRIX_CELLS_MAX, "max_s": sweep.max_s},
        "ended": ended,
        "restored": restored,
    }
    failures = [o for o in outcomes if o.failed or o.skipped]
    report["passed"] = not failures and not unrestored
    sheet: bytes | None = None
    try:
        sheet = await asyncio.to_thread(_keep, ctx, sweep, outcomes, report)
    except OSError as exc:
        report["evidence"] = None
        report["evidence_error"] = str(exc)
    report["cells"] = [outcome.to_json() for outcome in outcomes]
    result = text("\n".join(summary(report)), error=not report["passed"], data=report)
    if sweep.return_image and sheet is not None:
        result["content"].append(
            {"type": "image", "data": base64.b64encode(sheet).decode("ascii"), "mimeType": "image/png"}
        )
    return result


async def _device(ctx: ToolContext, udid: str | None) -> DeviceInstance:
    """The device a group of cells runs on: the agent's own, or one named in ``devices`` that no other agent uses."""
    if udid is None:
        return await ready_device(ctx)
    others = ctx.others_on(udid)
    if others:
        names = ", ".join(agent.title for agent in others)
        raise ToolRefused(
            f"{udid} is worked on by another agent ({names}): sweep only devices no other agent uses", "held"
        )
    return await ready_device(ctx, udid)


def _require(ctx: ToolContext, instance: DeviceInstance, sweep: _Sweep, cells: Sequence[Cell]) -> None:
    axes = set(cells[0].settings)
    if sweep.steps is not None:
        require(ctx, instance, (Capability.INPUT_TOUCH,), "sim_matrix's steps")
    if "orientation" in axes:
        if instance.kind == "physical":
            raise ToolRefused(
                "a real iPhone is turned in the hand: sweep orientation on a simulator or an Android device",
                "unsupported",
            )
        require(ctx, instance, (Capability.ROTATE,), "sim_matrix's orientation")
    if axes & {"text_size", "contrast", "reduce_motion"}:
        require(ctx, instance, (Capability.ACCESSIBILITY,), "sim_matrix's text size, contrast and reduce motion")
    if "appearance" in axes:
        require(ctx, instance, (Capability.APPEARANCE,), "sim_matrix's appearance")


async def _on_device(
    ctx: ToolContext,
    instance: DeviceInstance,
    sweep: _Sweep,
    cells: Sequence[Cell],
    outcomes: list[Outcome],
    began: float,
    checks: Sequence[CellCheck],
) -> tuple[list[str], str | None]:
    """Run one device's cells, then put back what they changed -- however they ended. Answers what was put back, or
    could not be, and why the sweep ended early, if it did."""
    limit = ctx.config.snapshot_max_elements
    axes = list(cells[0].settings)
    await ctx.actions.read(instance, ctx.caller, limit)
    lay: Orientation = instance.orientation
    display: DisplayState | None = None
    if set(axes) - {"orientation"}:
        try:
            display = await ctx.manager.control(instance).display(instance.udid)
        except DeviceControlError as exc:
            raise ToolRefused(
                f"nothing was changed: the device's settings could not be read to put back: {exc}",
                "failed",
            ) from exc
    changes = ctx.manager.changes(instance)
    now: dict[str, Any] = {}
    ended: str | None = None
    try:
        for cell in cells:
            if ctx.clock() - began > sweep.max_s:
                outcomes.append(Outcome(cell, instance.name, skipped=f"out of time: max_s is {sweep.max_s}"))
                continue
            outcome = Outcome(cell, instance.name)
            outcomes.append(outcome)
            await _settings(ctx, instance, changes, cell, outcome, now)
            await _cell(ctx, instance, sweep, outcome, checks)
    except _Ended as exc:
        ended = exc.reason
    except BaseException:
        await _put_back(ctx, instance, changes, axes, now, lay, display)
        raise
    return await _put_back(ctx, instance, changes, axes, now, lay, display), ended


async def _settings(
    ctx: ToolContext, instance: DeviceInstance, changes: Changes, cell: Cell, outcome: Outcome, now: dict[str, Any]
) -> None:
    """Make the cell's settings that differ from the device's now. Raises `_Ended` when the device refuses one."""
    for axis, value in cell.settings.items():
        if now.get(axis, _UNSET) == value:
            continue
        try:
            await _set(ctx, instance, changes, axis, value)
        except (DeviceControlError, ActionError) as exc:
            outcome.failed, outcome.skipped = True, f"{axis} could not be set: {exc}"
            raise _Ended(f"the device refused {axis} {_said(axis, value)}: {exc}") from exc
        now[axis] = value


_UNSET = object()


async def _set(ctx: ToolContext, instance: DeviceInstance, changes: Changes, axis: str, value: Any) -> None:
    if axis == "orientation":
        wanted: Orientation = "portrait_upside_down" if value == "upside_down" else value
        await ctx.actions.rotate(instance, ctx.caller, wanted, max_elements=ctx.config.snapshot_max_elements)
    elif axis == "appearance":
        await changes.appearance(value)
    elif axis == "text_size":
        await changes.text_size(value)
    elif axis == "contrast":
        await changes.contrast(value)
    else:
        await changes.reduce_motion(value)


async def _cell(
    ctx: ToolContext, instance: DeviceInstance, sweep: _Sweep, outcome: Outcome, checks: Sequence[CellCheck]
) -> None:
    """One cell once its settings are made: relaunch, steps, wait, the screen read and its picture taken."""
    limit = ctx.config.snapshot_max_elements
    try:
        if sweep.relaunch is not None:
            await ctx.manager.control(instance).launch(instance.udid, sweep.relaunch, terminate_running=True)
        if sweep.steps is not None:
            acted = await ctx.actions.perform(
                instance,
                ctx.caller,
                sweep.steps,
                snapshot="none",
                cursor=ctx.config.agent_cursor,
                lead_ms=ctx.config.cursor_lead_ms,
                max_elements=limit,
                guard=sweep.guard,
                allow_stale=sweep.allow_stale,
            )
            outcome.failed = acted.failed
            outcome.steps = "ok" if not acted.failed else _first_failure(acted.text)
        waited = await ctx.actions.wait(instance, ctx.caller, sweep.wait, max_elements=limit)
        outcome.waited = waited.line
        snapshot = await ctx.actions.read(instance, ctx.caller, limit)
        outcome.digest, outcome.elements = snapshot.digest, len(snapshot.elements)
        shots, shown = await ctx.actions.pictures(
            instance, ctx.caller, width=sweep.width, region=sweep.region, max_elements=limit
        )
    except (ActionError, DeviceControlError) as exc:
        outcome.failed = True
        outcome.steps = outcome.steps or f"failed: {exc}"
        return
    outcome.jpeg, outcome.size_pt = shots[0].jpeg, (shown.width, shown.height)
    for check in checks:
        try:
            outcome.checks[check.name] = await check.check(ctx, instance)
        except (ActionError, DeviceControlError) as exc:
            outcome.checks[check.name] = {"error": str(exc)}


def _first_failure(said: str) -> str:
    failed = [line for line in said.splitlines() if line.startswith(("failed", "error"))]
    return failed[0] if failed else "a step failed"


async def _put_back(
    ctx: ToolContext,
    instance: DeviceInstance,
    changes: Changes,
    axes: Sequence[str],
    now: Mapping[str, Any],
    lay: Orientation,
    display: DisplayState | None,
) -> list[str]:
    """Put back each setting the sweep changed, newest axis first, then how the device lay."""
    said: list[str] = []
    was = {
        "appearance": getattr(display, "appearance", None),
        "text_size": getattr(display, "text_size", None),
        "contrast": getattr(display, "contrast", None),
        "reduce_motion": getattr(display, "reduce_motion", None),
    }
    for axis in reversed([axis for axis in axes if axis != "orientation" and axis in now]):
        before = was[axis]
        if before is None:
            said.append(
                f"could not put back {axis}: the device did not say what it was; left at {_said(axis, now[axis])}"
            )
            continue
        if before == now[axis]:
            said.append(f"{axis} {_said(axis, before)} as it was")
            continue
        try:
            await _set(ctx, instance, changes, axis, before)
        except (DeviceControlError, ActionError) as exc:
            said.append(f"could not put back {axis} {_said(axis, before)}: {exc}")
        else:
            said.append(f"{axis} put back to {_said(axis, before)}")
    if "orientation" in now:
        shown = "upside_down" if lay == "portrait_upside_down" else lay
        if now["orientation"] == shown:
            said.append(f"orientation {shown} as it was")
        else:
            try:
                await _set(ctx, instance, changes, "orientation", shown)
            except (DeviceControlError, ActionError) as exc:
                said.append(f"could not put back orientation {shown}: {exc}")
            else:
                said.append(f"orientation put back to {shown}")
    return said


def _diffs(outcomes: Sequence[Outcome], base: int) -> None:
    """Each cell's picture compared with the base cell's -- or, for a cell of another shape (another orientation),
    with the first cell before it of its own shape."""
    reference = outcomes[base - 1]
    for index, outcome in enumerate(outcomes):
        if outcome.jpeg is None or outcome.size_pt is None:
            continue
        if outcome is reference:
            outcome.diff_pct, outcome.diff_with = 0.0, base
            continue
        others = [reference, *outcomes[:index]]
        alike = next((other for other in others if other.jpeg and _alike(other.size_pt, outcome.size_pt)), None)
        if alike is None:
            outcome.diff_note = (
                f"cell {base}, the base, has no picture" if reference.jpeg is None else "no cell of its shape before it"
            )
            continue
        assert alike.jpeg is not None
        try:
            compared = compare(alike.jpeg, outcome.jpeg, size=outcome.size_pt).comparison
        except PictureUnreadable as exc:
            outcome.diff_note = str(exc)
            continue
        outcome.diff_pct, outcome.diff_with = compared.changed_pct, alike.cell.number


def _alike(one: tuple[float, float] | None, two: tuple[float, float]) -> bool:
    """Whether pictures of these sizes, in points, are the same shape."""
    return one is not None and abs((one[0] / one[1]) / (two[0] / two[1]) - 1) <= SHAPE_SLACK


def _keep(ctx: ToolContext, sweep: _Sweep, outcomes: Sequence[Outcome], report: dict[str, Any]) -> bytes:
    """Write each cell's picture, the contact sheet and the report into a folder of the sweep's own, for its owner
    alone, and let the oldest sweeps go past ``recording.keep``. Answers the sheet."""
    root = default_folder(ctx.config) / EVIDENCE
    ensure_private_dir(root)
    folder = _folder(root, outcomes, sweep.label)
    ensure_private_dir(folder)
    for outcome in outcomes:
        if outcome.jpeg is not None:
            path = folder / f"cell-{outcome.cell.number:02d}-{_slug(outcome.name)}.jpg"
            write_atomic(path, outcome.jpeg, mode=0o600)
            outcome.screenshot = str(path)
    tiles = [
        Tile(
            outcome.jpeg,
            f"{outcome.cell.number}. {outcome.name}",
            _note(outcome, sweep.base) + _audited(outcome),
            failed=outcome.failed or outcome.skipped is not None,
        )
        for outcome in outcomes
    ]
    sheet = matrix_sheet(tiles)
    sheet_path, report_path = folder / "sheet.png", folder / "report.json"
    write_atomic(sheet_path, sheet, mode=0o600)
    report["evidence"] = {"folder": str(folder), "sheet": str(sheet_path), "report": str(report_path)}
    document = {**report, "cells": [outcome.to_json() for outcome in outcomes]}
    write_atomic(report_path, json.dumps(document, indent=1).encode("utf-8"), mode=0o600)
    kept = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in kept[max(ctx.config.recording_keep, 1) :]:
        shutil.rmtree(old, ignore_errors=True)
    return sheet


def _folder(root: Path, outcomes: Sequence[Outcome], label: str) -> Path:
    started = datetime.now().astimezone()
    device = outcomes[0].device_name or "device"
    nth = 1
    while (root / (recording_stem(started, device, label, nth) + ".matrix")).exists():
        nth += 1
    return root / (recording_stem(started, device, label, nth) + ".matrix")


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]


def _audited(outcome: Outcome) -> str:
    """A cell's audit, as its caption on the sheet says it."""
    said = outcome.checks.get("audit")
    if not isinstance(said, dict) or "line" not in said:
        return ""
    found = sum(int(said.get(severity) or 0) for severity in SEVERITIES)
    return f" · {found} finding{'s' if found != 1 else ''}" if found else " · no findings"


def _note(outcome: Outcome, base: int) -> str:
    if outcome.skipped:
        return f"skipped: {outcome.skipped}"
    if outcome.failed:
        return outcome.steps or "failed"
    if outcome.diff_pct is not None:
        return "base" if outcome.cell.number == base else f"{outcome.diff_pct:.1f}% differs from {outcome.diff_with}"
    return outcome.diff_note or ""


def summary(report: Mapping[str, Any]) -> list[str]:
    """The sweep as an agent reads it: one line per cell, then what was put back and where the evidence is."""
    cells = report["cells"]
    ran = sum(1 for cell in cells if not cell["skipped"])
    lines = [
        f"swept {ran} of {len(cells)} cells in {report['duration_s']:g}s; each picture compared with cell "
        f"{report['base']}, or the first cell of its shape"
    ]
    if report["ended"]:
        lines.append(f"ended early: {report['ended']}")
    for cell in cells:
        if cell["skipped"]:
            state = f"skipped: {cell['skipped']}"
        else:
            steps = cell["steps"] or "no steps"
            digest = f"#{cell['digest'][:4]} ({cell['elements']} elements)" if cell["digest"] else "screen not read"
            if cell["diff_pct"] is not None:
                diff = (
                    "base"
                    if cell["cell"] == report["base"]
                    else f"{cell['diff_pct']:g}% differs from {cell['diff_with']}"
                )
            else:
                diff = cell["diff_note"] or "no picture"
            state = f"{'FAILED ' if cell['failed'] else ''}{steps} · {digest} · {diff}"
        lines.append(f"{cell['cell']:>2}. {cell['name']}: {state}")
        for name, answer in cell["checks"].items():
            if isinstance(answer, dict) and isinstance(answer.get("line"), str):
                lines.append(f"    {name}: {answer['line']}")
                lines += [f"      {listed}" for listed in answer.get("listed") or []]
            else:
                lines.append(f"    {name}: {json.dumps(answer)[:200]}")
    if report["restored"]:
        lines.append("restored: " + "; ".join(report["restored"]))
    evidence = report.get("evidence")
    if evidence:
        lines.append(
            f"evidence: {evidence['sheet']} · {evidence['report']} (each cell's picture in {evidence['folder']})"
        )
    elif report.get("evidence_error"):
        lines.append(f"note: the evidence could not be kept: {report['evidence_error']}")
    return lines


TOOL = make_tool("sim_matrix", (Capability.SCREENSHOT,), make_run(CELL_CHECKS))
