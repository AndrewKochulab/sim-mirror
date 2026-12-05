# SPDX-License-Identifier: Apache-2.0
"""`sim_motion`: play steps while taking pictures of the screen many times a second, and answer with the motion they
show -- measured, and checked against what the agent expects -- so an agent can verify an animation, a drag or a
scroll without a person watching a recording.

The capture is `core.motion`'s and the reading `perception.motion`'s. Regions to follow (``track``) and parts to leave
out (``ignore``) are named the way `sim_screenshot` names a region. Checks (``expect``) are refused before anything
plays when they are malformed, so a typo never costs a gesture. A step that fails, a check that fails, or one the run
cannot judge makes the answer an error; the report is in it all the same.

The evidence -- a contact sheet of the pictures that matter, with each tracked region outlined, and the report as JSON
-- is kept in a ``motion`` folder in the recording folder, for its owner alone; the newest ``recording.keep`` captures
are kept there.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import time
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from sim_mirror.connectors.base import Capability, Crop
from sim_mirror.core.actions import Acted
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.motion import MotionCapture
from sim_mirror.core.recordings import RecordingRefused, default_folder, label_slug, recording_stem
from sim_mirror.core.refusals import ObserveGuard
from sim_mirror.core.timeline import timeline
from sim_mirror.perception.motion.analysis import Motion, analyse, report
from sim_mirror.perception.motion.checks import CheckRefused, Verdict, judge, parse, passed
from sim_mirror.perception.motion.frames import PictureUnreadable, Rect
from sim_mirror.perception.motion.sheet import contact_sheet, pick
from sim_mirror.storage.private import ensure_private_dir, write_atomic
from sim_mirror.tools.act import timeline_arg
from sim_mirror.tools.context import ToolContext, flag_arg, make_tool, ready_device, require, whole_arg
from sim_mirror.tools.results import SHUT_DOWN, Result, ToolRefused, text
from sim_mirror.tools.schemas import (
    MOTION_BEFORE_MS,
    MOTION_FPS,
    MOTION_IGNORE_MAX,
    MOTION_MAX_MS,
    MOTION_SETTLE_MS,
    MOTION_TRACK_MAX,
    MOTION_WIDTH,
)

DEFAULTS = {"fps": 60, "width": 240, "before_ms": 200, "settle_ms": 500, "max_ms": 5000}
NAME = re.compile(r"^[a-z][a-z0-9_-]{0,23}$")
#: Where a capture's evidence is kept, inside the recording folder.
EVIDENCE = "motion"


def _regions_arg(args: Mapping[str, Any]) -> tuple[dict[str, Any], list[Any]]:
    track = args.get("track") or {}
    if not isinstance(track, dict) or len(track) > MOTION_TRACK_MAX:
        raise ToolRefused(f'track names at most {MOTION_TRACK_MAX} regions: {{"header": {{"view": "e4"}}}}')
    for name in track:
        if not NAME.match(name):
            raise ToolRefused(f"a tracked region's name is lower-case letters, digits, - and _: not {name!r}")
    ignore = args.get("ignore") or []
    if not isinstance(ignore, list) or len(ignore) > MOTION_IGNORE_MAX:
        raise ToolRefused(f"ignore lists at most {MOTION_IGNORE_MAX} regions")
    return track, ignore


def _rect(crop: Crop) -> Rect:
    return Rect(crop.x, crop.y, crop.width, crop.height)


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    numbers = {
        "fps": whole_arg(args.get("fps"), DEFAULTS["fps"], MOTION_FPS, "fps"),
        "width": whole_arg(args.get("width"), DEFAULTS["width"], MOTION_WIDTH, "width"),
        "before_ms": whole_arg(args.get("before_ms"), DEFAULTS["before_ms"], MOTION_BEFORE_MS, "before_ms"),
        "settle_ms": whole_arg(args.get("settle_ms"), DEFAULTS["settle_ms"], MOTION_SETTLE_MS, "settle_ms"),
        "max_ms": whole_arg(args.get("max_ms"), DEFAULTS["max_ms"], MOTION_MAX_MS, "max_ms"),
    }
    track_args, ignore_args = _regions_arg(args)
    try:
        checks = parse(args.get("expect"), list(track_args))
    except CheckRefused as exc:
        raise ToolRefused(f"nothing was played: {exc}") from None
    steps = args.get("steps")
    keep = args.get("evidence", True)
    if not isinstance(keep, bool):
        raise ToolRefused("evidence is true or false")
    return_image = flag_arg(args.get("return_image"), "return_image")
    if return_image and not keep:
        raise ToolRefused("return_image shows the evidence's contact sheet: leave evidence on")
    try:
        label = label_slug(args.get("label"))
    except RecordingRefused as exc:
        raise ToolRefused(str(exc)) from None
    guard = ObserveGuard.of(
        ctx.config.agent_observe,
        ctx.config.agent_observe_words,
        confirmed=flag_arg(args.get("confirm"), "confirm"),
        languages=ctx.config.agent_observe_languages,
    )
    allow_stale = flag_arg(args.get("allow_stale"), "allow_stale")
    wanted = timeline_arg(args.get("timeline"))
    instance = await ready_device(ctx)
    if steps is not None:
        require(ctx, instance, (Capability.INPUT_TOUCH,), "sim_motion's steps")
    limit = ctx.config.snapshot_max_elements
    track = {
        name: _rect(await ctx.actions.area(instance, ctx.caller, where, limit)) for name, where in track_args.items()
    }
    ignore = [_rect(await ctx.actions.area(instance, ctx.caller, where, limit)) for where in ignore_args]

    #: When the steps began playing, on this Mac's clock -- or the capture, with no steps.
    began: list[float] = []

    async def play() -> Acted:
        began.append(time.time())
        return await ctx.actions.perform(
            instance,
            ctx.caller,
            steps,
            snapshot="none",
            cursor=ctx.config.agent_cursor,
            lead_ms=ctx.config.cursor_lead_ms,
            max_elements=limit,
            guard=guard,
            allow_stale=allow_stale,
        )

    capture = MotionCapture(
        instance, width=numbers["width"], fps=numbers["fps"], ignore=ignore, clock=ctx.clock, sleep=ctx.sleep
    )
    measured = time.time()
    captured = await capture.run(
        play if steps is not None else None,
        before_s=numbers["before_ms"] / 1000,
        settle_s=numbers["settle_ms"] / 1000,
        max_s=numbers["max_ms"] / 1000,
    )
    # Every picture kept was decoded once already, as it was taken (`core.motion`).
    motion = await asyncio.to_thread(
        analyse,
        captured.frames,
        scale=captured.scale,
        track=track,
        ignore=ignore,
        gestures=captured.gestures,
        settled=captured.settled,
    )
    verdicts = judge(motion, checks)
    said = report(motion)
    said["checks"] = [verdict.to_json() for verdict in verdicts]
    said["passed"] = passed(verdicts)
    sheet: bytes | None = None
    if keep:
        folder = default_folder(ctx.config) / EVIDENCE
        stem = _stem(folder, instance, label)
        try:
            sheet, paths = await asyncio.to_thread(
                _keep,
                folder,
                stem,
                [frame.data for frame in captured.frames],
                motion,
                verdicts,
                said,
                ctx.config.recording_keep,
            )
        except (OSError, PictureUnreadable) as exc:
            said["evidence"] = None
            said["evidence_error"] = str(exc)
        else:
            said["evidence"] = paths
    acted = captured.acted
    lines = [*(acted.text.splitlines() if acted is not None else []), *summary(said, captured.trouble)]
    if wanted is not None:
        started = began[0] if began else measured
        starts = [started + mark for mark in acted.marks] if acted is not None else [measured]
        lines += await timeline(instance, ctx.manager.control(instance), wanted, measured, starts)
    if acted is not None and acted.failed and await ctx.manager.gone(ctx.scope, ctx.udid):
        lines.append(SHUT_DOWN)
    error = (acted is not None and acted.failed) or said["passed"] is False
    result = text("\n".join(lines), error=error, data=said)
    if return_image and sheet is not None:
        result["content"].append(
            {"type": "image", "data": base64.b64encode(sheet).decode("ascii"), "mimeType": "image/png"}
        )
    return result


def _stem(folder: Path, instance: DeviceInstance, label: str) -> str:
    started = datetime.now().astimezone()
    nth = 1
    while True:
        stem = recording_stem(started, instance.name, label, nth) + ".motion"
        if not (folder / f"{stem}.png").exists() and not (folder / f"{stem}.json").exists():
            return stem
        nth += 1


def _keep(
    folder: Path,
    stem: str,
    pictures: Sequence[bytes],
    motion: Motion,
    verdicts: Sequence[Verdict],
    said: dict[str, Any],
    keep: int,
) -> tuple[bytes, dict[str, str]]:
    """Write the contact sheet and the report, for their owner alone, and let the oldest captures go past `keep`."""
    ensure_private_dir(folder)
    sheet = contact_sheet(pictures, pick(motion, verdicts), motion)
    png, report_file = folder / f"{stem}.png", folder / f"{stem}.json"
    paths = {"sheet": str(png), "report": str(report_file)}
    write_atomic(png, sheet, mode=0o600)
    write_atomic(report_file, json.dumps({**said, "evidence": paths}, indent=1).encode("utf-8"), mode=0o600)
    kept = sorted(folder.glob("*.motion.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    for old in kept[max(keep, 1) :]:
        for gone in (old, old.with_suffix(".png")):
            gone.unlink(missing_ok=True)
    return sheet, paths


def summary(said: Mapping[str, Any], trouble: str = "") -> list[str]:
    """The report as an agent reads it: a few lines, the checks last."""
    motion = said["motion"]
    lines = [
        f"captured {said['frames']} pictures in {said['duration_ms'] / 1000:.2f}s ({said['sampled_fps']:.0f} a second, "
        f"longest gap {said['longest_gap_ms']}ms) at {said['size'][0]}x{said['size'][1]}px"
    ]
    if trouble:
        lines.append(f"note: taking pictures stopped early: {trouble}")
    if said["gestures"]:
        lines.append(
            "gestures: " + ", ".join(f"{g['kind']} +{g['start_ms']}..+{g['end_ms']}ms" for g in said["gestures"])
        )
    runs = motion["runs"]
    if runs:
        spans = ", ".join(f"+{run['start_ms']}..+{run['end_ms']}ms" for run in runs)
        lines.append(
            f"motion: {len(runs)} run{'s' if len(runs) != 1 else ''} ({spans}), {motion['fps']:.0f} changed pictures a "
            f"second, longest hold {motion['longest_hold_ms']}ms, {len(motion['hitches'])} hitch"
            f"{'es' if len(motion['hitches']) != 1 else ''} over {motion['hitch_ms']}ms, {len(motion['jumps'])} jump"
            f"{'s' if len(motion['jumps']) != 1 else ''}"
        )
    else:
        lines.append("motion: nothing moved")
    settle = said["settle"]
    if not settle["settled"]:
        lines.append(f"settle: still moving when the capture ended at +{said['duration_ms']}ms")
    elif settle["last_change_ms"] is not None:
        after = settle["after_gestures_ms"]
        tail = f", {after}ms after the last gesture" if after is not None else ""
        lines.append(f"settle: last change +{settle['last_change_ms']}ms{tail}")
    for name, region in said["regions"].items():
        lines.append(_region_line(name, region))
    checks = said.get("checks") or []
    if checks:
        good = sum(1 for check in checks if check["passed"] is True)
        lines.append(f"checks: {good} of {len(checks)} passed")
        for check in checks:
            mark = {True: "pass", False: "FAIL", None: "NOT JUDGED"}[check["passed"]]
            where = f" at +{check['at_ms']}ms (picture {check['frame']})" if check["frame"] is not None else ""
            lines.append(f"  {mark} {json.dumps(check['check'])}: {check['detail']}{where}")
    evidence = said.get("evidence")
    if evidence:
        lines.append(f"evidence: {evidence['sheet']} · {evidence['report']}")
    elif said.get("evidence_error"):
        lines.append(f"note: the evidence could not be kept: {said['evidence_error']}")
    return lines


def _region_line(name: str, region: Mapping[str, Any]) -> str:
    if "unfollowed" in region:
        return f"{name}: not followed: {region['unfollowed']}"
    final, extent = region["final"], region["extent"]
    lost = f", lost at +{region['lost_at_ms']}ms" if region["lost_at_ms"] is not None else ""
    return (
        f"{name}: out to {extent[0]:g},{extent[1]:g}pt, ended at {final[0]:+g},{final[1]:+g}pt, peak "
        f"{region['peak_speed_pt_s']}pt/s, overshoot {region['overshoot_pt']:g}pt, "
        f"{'one direction' if region['monotonic'] else 'turned back'}, {region['changed_pct_max']:g}% of its pixels "
        f"changed at most{lost}"
    )


TOOL = make_tool("sim_motion", (Capability.SCREENSHOT,), run)
