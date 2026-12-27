# SPDX-License-Identifier: Apache-2.0
"""`sim_compare`: the screen -- or a region of it, or a picture saved earlier -- compared with a reference picture, a
baseline taken before or a design exported from a design tool, as a person would compare them (`perception.compare`):
the share of pixels that differ, pass or fail against a threshold, and boxes around what differs.

``save_baseline: true`` records the reference instead: the screen, or the region, saved as the file ``reference``
names -- refused when one is there already, unless ``overwrite: true`` -- so the next call compares with it.

Both the reference and a saved ``image`` are read only from where a screenshot may be saved (`screenshot.places`):
the folder the agent named for its builds, the folders its client works in, the scope's folder, the recording folder,
or another checkout of the repository the scope's folder is in. A reference is a PNG or a JPEG of any size; it is
brought to the points the compared picture shows, so a baseline taken at another width or a design exported at 3x
compares all the same. Masks name parts left out -- a clock, a caret, an avatar -- as ``sim_screenshot``'s region does,
in the screen's points; for a saved ``image``, rectangles in its points (its pixels divided by ``scale``).

The evidence -- the reference, the picture compared and a heat map of where they differ, side by side, and the report
as JSON -- is kept in the recording folder's ``compare`` folder, for its owner alone; the newest ``recording.keep``
comparisons are kept. A comparison that fails is an error result, its report in it all the same.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from sim_mirror.build.checkouts import home_checkout
from sim_mirror.connectors.base import Capability, Crop
from sim_mirror.core.recordings import RecordingRefused, default_folder, label_slug, recording_stem
from sim_mirror.perception.compare import (
    DEFAULT_THRESHOLD_PCT,
    DEFAULT_TOLERANCE,
    THRESHOLD_BOUNDS,
    TOLERANCE_BOUNDS,
    Compared,
    PictureUnreadable,
    Rect,
    compare,
    decode,
)
from sim_mirror.storage.private import ensure_private_dir, write_atomic
from sim_mirror.tools.context import ToolContext, flag_arg, make_tool, ready_device, require, whole_arg
from sim_mirror.tools.results import Result, ToolRefused, text
from sim_mirror.tools.schemas import COMPARE_MASKS_MAX, COMPARE_SCALE, COMPARE_WIDTH
from sim_mirror.tools.screenshot import destination, places

#: Where a comparison's evidence is kept, inside the recording folder.
EVIDENCE = "compare"
DEFAULT_WIDTH = 800
#: The largest reference or image file read, in bytes.
FILE_MAX = 64 * 1024 * 1024


def _number(value: object, default: float, bounds: tuple[float, float], name: str) -> float:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int | float) or not bounds[0] <= value <= bounds[1]:
        raise ToolRefused(f"{name} is a number from {bounds[0]:g} to {bounds[1]:g}")
    return float(value)


def _rect(value: object) -> Rect:
    if (
        isinstance(value, dict)
        and set(value) == {"x", "y", "w", "h"}
        and all(not isinstance(value[key], bool) and isinstance(value[key], int | float) for key in value)
        and value["w"] > 0
        and value["h"] > 0
    ):
        return (float(value["x"]), float(value["y"]), float(value["w"]), float(value["h"]))
    raise ToolRefused('a mask on a saved image is a rectangle in its points: {"x", "y", "w", "h"}')


def _masks_arg(value: object) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > COMPARE_MASKS_MAX:
        raise ToolRefused(
            f'mask lists at most {COMPARE_MASKS_MAX} regions: a ref, {{"view": ref}} or {{"x", "y", "w", "h"}}'
        )
    return value


def _read(path: Path, name: str) -> bytes:
    if not path.is_file():
        hint = ": save one first with save_baseline: true" if name == "reference" else ""
        raise ToolRefused(f"there is no {name} at {path}{hint}", "not_found")
    if path.stat().st_size > FILE_MAX:
        raise ToolRefused(f"the {name} at {path} is larger than {FILE_MAX // (1024 * 1024)} MB")
    return path.read_bytes()


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    allowed = places(ctx)
    home = home_checkout(ctx.folder) if ctx.folder is not None else None
    if args.get("reference") is None:
        raise ToolRefused("reference names the picture to compare with: a PNG or a JPEG file")
    saves = flag_arg(args.get("save_baseline"), "save_baseline")

    def looks_at(path: Path) -> bool:
        """A picture only looked at may be one from before this scope's folder was its own."""
        return not saves and ctx.recordings is not None and ctx.recordings.may_look_at(ctx.config, path)

    reference = destination(args.get("reference"), allowed, home=home, name="reference", suffix=".png", also=looks_at)
    assert reference is not None
    image = destination(args.get("image"), allowed, home=home, name="image", also=looks_at)
    tolerance = _number(args.get("tolerance"), DEFAULT_TOLERANCE, TOLERANCE_BOUNDS, "tolerance")
    threshold = _number(args.get("threshold_pct"), DEFAULT_THRESHOLD_PCT, THRESHOLD_BOUNDS, "threshold_pct")
    masks = _masks_arg(args.get("mask"))
    return_image = flag_arg(args.get("return_image"), "return_image")
    try:
        label = label_slug(args.get("label"))
    except RecordingRefused as exc:
        raise ToolRefused(str(exc)) from None
    if saves:
        if image is not None:
            raise ToolRefused("save_baseline saves the screen as the reference: leave image out")
        return await _save_baseline(args, ctx, reference)
    if flag_arg(args.get("overwrite"), "overwrite"):
        raise ToolRefused("overwrite goes with save_baseline: true")
    wanted = await asyncio.to_thread(_read, reference, "reference")
    if image is not None:
        if args.get("region") is not None:
            raise ToolRefused("region is a part of the screen: a saved image is compared whole")
        scale = _number(args.get("scale"), 1.0, COMPARE_SCALE, "scale")
        data = await asyncio.to_thread(_read, image, "image")
        size = await asyncio.to_thread(_points, data, scale)
        rects = [_rect(mask) for mask in masks]
        compared_with, device = str(image), "image"
    else:
        if args.get("scale") is not None:
            raise ToolRefused("scale is for a saved image: the screen is compared in its own points")
        data, shown, device, rects = await _screen(args, ctx, masks)
        size = (shown.width, shown.height)
        compared_with = "the screen" if args.get("region") is None else f"the region at {_where(shown)}"
    try:
        done = await asyncio.to_thread(
            compare, wanted, data, size=size, masks=rects, tolerance=tolerance, threshold_pct=threshold
        )
    except PictureUnreadable as exc:
        raise ToolRefused(str(exc), "unreadable") from None
    said: dict[str, Any] = {**done.comparison.to_json(), "reference": str(reference), "compared": compared_with}
    picture: bytes | None = None
    try:
        picture = await asyncio.to_thread(_keep, ctx, done, said, device, label)
    except OSError as exc:
        said["evidence"], said["evidence_error"] = None, str(exc)
    lines = [f"compared {compared_with} with {reference}", done.comparison.line(), *done.comparison.box_lines()]
    lines.append(_evidence_line(said))
    result = text("\n".join(lines), error=not done.comparison.passed, data=said)
    if return_image and picture is not None:
        result["content"].append(
            {"type": "image", "data": base64.b64encode(picture).decode("ascii"), "mimeType": "image/png"}
        )
    return result


def _where(crop: Crop) -> str:
    return f"x {crop.x:g} y {crop.y:g} w {crop.width:g} h {crop.height:g} pt"


def _points(data: bytes, scale: float) -> tuple[float, float]:
    """The points a saved image shows: its pixels divided by `scale`."""
    picture = decode(data)
    return (picture.width / scale, picture.height / scale)


async def _screen(
    args: Mapping[str, Any], ctx: ToolContext, masks: Sequence[Any]
) -> tuple[bytes, Crop, str, list[Rect]]:
    """The screen, or the region, as a picture; the points it shows; the device's name; and the masks as rectangles
    in those points."""
    width = whole_arg(args.get("width"), DEFAULT_WIDTH, COMPARE_WIDTH, "width")
    instance = await ready_device(ctx)
    require(ctx, instance, (Capability.SCREENSHOT,), "sim_compare")
    limit = ctx.config.snapshot_max_elements
    shots, shown = await ctx.actions.pictures(
        instance, ctx.caller, width=width, region=args.get("region"), max_elements=limit
    )
    rects = []
    for mask in masks:
        area = await ctx.actions.area(instance, ctx.caller, mask, limit)
        rects.append((area.x - shown.x, area.y - shown.y, area.width, area.height))
    return shots[0].jpeg, shown, instance.name, rects


async def _save_baseline(args: Mapping[str, Any], ctx: ToolContext, reference: Path) -> Result:
    if reference.exists() and not flag_arg(args.get("overwrite"), "overwrite"):
        raise ToolRefused(f"{reference} is there already: give overwrite: true to replace the baseline", "not_allowed")
    for unused in ("mask", "tolerance", "threshold_pct", "scale"):
        if args.get(unused) is not None:
            raise ToolRefused(f"{unused} is for comparing: save_baseline only saves the screen")
    data, shown, _device, _rects = await _screen(args, ctx, [])
    png = await asyncio.to_thread(_as_file, data, reference)
    try:
        reference.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        await asyncio.to_thread(write_atomic, reference, png, mode=0o600)
    except OSError as exc:
        raise ToolRefused(f"could not save to {reference}: {exc.strerror or exc}", "failed") from exc
    return text(
        f"saved the baseline {reference} · {len(png)} bytes · {_where(shown)}; compare with it by calling sim_compare "
        "again without save_baseline",
        data={"reference": str(reference), "size_pt": [shown.width, shown.height], "bytes": len(png)},
    )


def _as_file(jpeg: bytes, path: Path) -> bytes:
    """The picture as the file's ending asks: the JPEG as it came, or written again as a PNG."""
    if path.suffix.lower() in (".jpg", ".jpeg"):
        return jpeg
    out = io.BytesIO()
    with Image.open(io.BytesIO(jpeg)) as picture:
        picture.save(out, format="PNG")
    return out.getvalue()


def _keep(ctx: ToolContext, done: Compared, said: dict[str, Any], device: str, label: str) -> bytes:
    """Write the evidence picture and the report, for their owner alone; let the oldest go past ``recording.keep``."""
    folder = default_folder(ctx.config) / EVIDENCE
    ensure_private_dir(folder)
    started = datetime.now().astimezone()
    nth = 1
    while (folder / f"{recording_stem(started, device, label, nth)}.compare.png").exists():
        nth += 1
    stem = recording_stem(started, device, label, nth) + ".compare"
    picture = done.picture()
    png, report = folder / f"{stem}.png", folder / f"{stem}.json"
    said["evidence"] = {"diff": str(png), "report": str(report)}
    write_atomic(png, picture, mode=0o600)
    write_atomic(report, json.dumps(said, indent=1).encode("utf-8"), mode=0o600)
    kept = sorted(folder.glob("*.compare.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    for old in kept[max(ctx.config.recording_keep, 1) :]:
        for gone in (old, old.with_suffix(".png")):
            gone.unlink(missing_ok=True)
    return picture


def _evidence_line(said: Mapping[str, Any]) -> str:
    evidence = said.get("evidence")
    if evidence:
        return f"evidence: {evidence['diff']} · {evidence['report']}"
    return f"note: the evidence could not be kept: {said.get('evidence_error')}"


TOOL = make_tool("sim_compare", (), run)
