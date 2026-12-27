# SPDX-License-Identifier: Apache-2.0
"""`sim_motion`: play steps while taking pictures of the screen many times a second, and answer with the motion they
show -- measured, and checked against what the agent expects -- so an agent can verify an animation, a drag or a
scroll without a person watching a recording.

The capture is `core.motion`'s and the reading `perception.motion`'s. Regions to follow (``track``) and parts to leave
out (``ignore``) are named the way `sim_screenshot` names a region. Checks (``expect``) are refused before anything
plays when they are malformed, so a typo never costs a gesture. A step that fails, a check that fails, or one the run
cannot judge makes the answer an error; the report is in it all the same.

A region tracked as ``{"ref": "e4"}`` is the element itself: its bounds are read from the screen's element tree over
and over while the pictures are taken (`core.motion`), rather than its pixels followed. The app's own frame timings
-- an Android app's statistics, a host's `seams.FrameTimingSource` -- are measured around the capture
(`core.frame_timings`) and reported beside what the pictures show, for the checks that read them.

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
from sim_mirror.core.actions import Acted, ActionError
from sim_mirror.core.frame_timings import Timing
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
from sim_mirror.tools.act import pressed_blocks, timeline_arg
from sim_mirror.tools.answers import acted_fields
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
from sim_mirror.web.console import watch_console
from sim_mirror.web.frames import WebFrameTimings

DEFAULTS = {"fps": 60, "width": 240, "before_ms": 200, "settle_ms": 500, "max_ms": 5000}
NAME = re.compile(r"^[a-z][a-z0-9_-]{0,23}$")
#: An app's identifier, as `app` names one: a bundle id or an Android package.
APP = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,199}$")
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


def _is_ref(where: object) -> bool:
    return isinstance(where, dict) and set(where) == {"ref"} and isinstance(where["ref"], str)


def _reads_of(reads: Sequence[tuple[float, Mapping[str, Crop | None]]], ref: str) -> list[tuple[float, Rect | None]]:
    """One element's place in each read of the bounds, in points."""
    placed: list[tuple[float, Rect | None]] = []
    for at, found in reads:
        crop = found.get(ref)
        placed.append((at, None if crop is None else _rect(crop)))
    return placed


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
    app = args.get("app")
    if app is not None and (not isinstance(app, str) or not APP.match(app)):
        raise ToolRefused("app is a bundle id or an Android package, such as com.example.app")
    wanted = timeline_arg(args.get("timeline"))
    web_timings = flag_arg(args.get("web_timings"), "web_timings")
    if web_timings and ctx.actions.web is None:
        raise ToolRefused(
            "web_timings measures a web view's page through its inspector, and this SimMirror reads none", "unsupported"
        )
    instance = await ready_device(ctx)
    if wanted is not None:
        await watch_console(ctx.actions.web, instance)
    if steps is not None:
        require(ctx, instance, (Capability.INPUT_TOUCH,), "sim_motion's steps")
    limit = ctx.config.snapshot_max_elements
    refs = {name: where["ref"] for name, where in track_args.items() if _is_ref(where)}
    bounds = None
    if refs:
        require(ctx, instance, (Capability.ELEMENT_TREE,), "a region tracked by its ref")
        try:
            bounds = await ctx.actions.bounds(instance, ctx.caller, sorted(set(refs.values())), limit)
        except ActionError as exc:
            raise ToolRefused(f"nothing was played: {exc}", exc.code) from None
    track = {
        name: _rect(
            await ctx.actions.area(instance, ctx.caller, {"view": refs[name]} if name in refs else where, limit)
        )
        for name, where in track_args.items()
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
        instance,
        width=numbers["width"],
        fps=numbers["fps"],
        ignore=ignore,
        clock=ctx.clock,
        sleep=ctx.sleep,
        bounds=bounds,
    )
    page = WebFrameTimings(ctx.actions.web) if web_timings and ctx.actions.web is not None else None
    timing = Timing(
        instance, control=ctx.manager.control(instance), host=ctx.frame_timings, app=app, clock=ctx.clock, web=page
    )
    await timing.begin()
    measured = time.time()
    captured = await capture.run(
        play if steps is not None else None,
        before_s=numbers["before_ms"] / 1000,
        settle_s=numbers["settle_ms"] / 1000,
        max_s=numbers["max_ms"] / 1000,
    )
    timings = await timing.end(captured.started)
    views = {name: _reads_of(captured.reads, ref) for name, ref in refs.items()}
    # Every picture kept was decoded once already, as it was taken (`core.motion`).
    motion = await asyncio.to_thread(
        analyse,
        captured.frames,
        scale=captured.scale,
        track=track,
        ignore=ignore,
        gestures=captured.gestures,
        settled=captured.settled,
        views=views,
        timings=timings,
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
    trouble = captured.trouble
    if captured.reads_trouble:
        said["bounds_error"] = captured.reads_trouble
    lines = [*(acted.text.splitlines() if acted is not None else []), *summary(said, trouble)]
    if wanted is not None:
        started = began[0] if began else measured
        starts = [started + mark for mark in acted.marks] if acted is not None else [measured]
        lines += await timeline(instance, ctx.manager.control(instance), wanted, measured, starts)
    if acted is not None and acted.failed and await ctx.manager.gone(ctx.scope, ctx.udid):
        lines.append(SHUT_DOWN)
    error = (acted is not None and acted.failed) or said["passed"] is False
    if ctx.fields and acted is not None:
        said |= acted_fields(acted)
    if acted is not None and acted.pressed:
        said["pressed"] = [held.to_json() for held in acted.pressed]
    result = text("\n".join(lines), error=error, data=said)
    result["content"].extend(pressed_blocks(acted.pressed if acted is not None else ()))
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
    if said.get("bounds_error"):
        lines.append(f"note: reading the elements' bounds stopped early: {said['bounds_error']}")
    for timings in said.get("timings") or []:
        lines.append("frames: " + _timings_line(timings))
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
    followed = ""
    if region.get("followed") == "bounds":
        every = region["read_every_ms"]
        placed = ", placed between reads" if region["interpolated"] else ""
        followed = (
            f" (by its bounds: {region['reads']} reads{f' every {every}ms' if every is not None else ''}{placed}; "
            f"resized {region['resized_pt']:g}pt)"
        )
    return (
        f"{name}{followed}: out to {extent[0]:g},{extent[1]:g}pt, ended at {final[0]:+g},{final[1]:+g}pt, peak "
        f"{region['peak_speed_pt_s']}pt/s, overshoot {region['overshoot_pt']:g}pt, "
        f"{'one direction' if region['monotonic'] else 'turned back'}, {region['changed_pct_max']:g}% of its pixels "
        f"changed at most{lost}"
    )


def _timings_line(said: Mapping[str, Any]) -> str:
    """A source's frame timings, as the report has them, in a line."""
    app = said.get("app")
    head = f"{said['source']}{f' ({app})' if app else ''}:"
    parts: list[str] = []
    if said.get("frames") is not None:
        jank = said.get("jank_pct")
        parts.append(f"{said['frames']} frames" + (f", {jank:g}% janky" if jank is not None else ""))
    times = said.get("frame_ms") or {}
    named = [f"{name} {times[name]:g}ms" for name in ("p50", "p90", "p99", "max") if times.get(name) is not None]
    if named:
        parts.append("frame time " + ", ".join(named))
    if said.get("missed_vsync") is not None:
        parts.append(f"{said['missed_vsync']} missed vsync")
    if said.get("long_tasks"):
        parts.append(f"{len(said['long_tasks'])} long tasks, longest {max(t['ms'] for t in said['long_tasks']):g}ms")
    if said.get("layout_shifts"):
        parts.append(f"{len(said['layout_shifts'])} layout shifts")
    if said.get("note"):
        parts.append(f"note: {said['note']}")
    return f"{head} {', '.join(parts)}" if parts else f"{head} nothing measured"


TOOL = make_tool("sim_motion", (Capability.SCREENSHOT,), run)
