# SPDX-License-Identifier: Apache-2.0
"""``sim-mirror compare``: two picture files compared as `sim_compare` compares the screen with a reference, with no
daemon and no device -- for a CI job that checks screenshots a test saved against the baselines kept in the
repository.

It exits 0 when the picture passes, 1 when it does not, and 2 when it could not compare (a file missing or not a
picture). ``--diff`` writes the side-by-side picture of where they differ; ``--json`` prints the report as JSON.
"""

from __future__ import annotations

import argparse
import contextlib
import json
from pathlib import Path
from typing import Any

from sim_mirror.cli.context import CliContext
from sim_mirror.perception.compare import (
    DEFAULT_THRESHOLD_PCT,
    DEFAULT_TOLERANCE,
    THRESHOLD_BOUNDS,
    TOLERANCE_BOUNDS,
    PictureUnreadable,
    Rect,
    compare,
    decode,
)
from sim_mirror.storage.private import write_atomic
from sim_mirror.tools.schemas import COMPARE_MASKS_MAX, COMPARE_SCALE

#: What a comparison that could not be made exits with: neither a pass nor a fail.
UNCOMPARED = 2


def _bounded(bounds: tuple[float, float], unit: str) -> Any:
    def parse(raw: str) -> float:
        with contextlib.suppress(ValueError):
            if bounds[0] <= (value := float(raw)) <= bounds[1]:
                return value
        raise argparse.ArgumentTypeError(f"{unit} from {bounds[0]:g} to {bounds[1]:g}")

    return parse


def _mask(raw: str) -> Rect:
    with contextlib.suppress(ValueError):
        x, y, w, h = (float(part) for part in raw.split(","))
        if w > 0 and h > 0:
            return (x, y, w, h)
    raise argparse.ArgumentTypeError("x,y,w,h in the picture's points, the width and height above 0")


def register(commands: Any) -> None:
    command = commands.add_parser(
        "compare", help="compare a picture with a reference picture, as sim_compare does; exit 1 when it differs"
    )
    command.add_argument("reference", type=Path, help="the baseline or design export: a PNG or a JPEG")
    command.add_argument("image", type=Path, help="the picture to check: a PNG or a JPEG")
    command.add_argument(
        "--scale",
        type=_bounded(COMPARE_SCALE, "pixels per point"),
        default=1.0,
        help="the picture's pixels per point, for its masks and boxes (default 1)",
    )
    command.add_argument(
        "--mask",
        type=_mask,
        action="append",
        default=[],
        metavar="X,Y,W,H",
        help=f"a part left out, in the picture's points; up to {COMPARE_MASKS_MAX}",
    )
    command.add_argument(
        "--tolerance",
        type=_bounded(TOLERANCE_BOUNDS, "a colour difference"),
        default=DEFAULT_TOLERANCE,
        help=f"the colour difference (ΔE76) above which a pixel differs (default {DEFAULT_TOLERANCE:g})",
    )
    command.add_argument(
        "--threshold",
        type=_bounded(THRESHOLD_BOUNDS, "a percentage"),
        default=DEFAULT_THRESHOLD_PCT,
        help=f"the share of pixels, in percent, that may differ and still pass (default {DEFAULT_THRESHOLD_PCT:g})",
    )
    command.add_argument("--diff", type=Path, help="write the side-by-side picture of the differences here, a PNG")
    command.add_argument("--json", action="store_true", help="print the report as JSON")
    command.set_defaults(handler=run)


def run(args: argparse.Namespace, ctx: CliContext) -> int:
    if len(args.mask) > COMPARE_MASKS_MAX:
        ctx.complain(f"sim-mirror compare: at most {COMPARE_MASKS_MAX} masks")
        return UNCOMPARED
    pictures = []
    for path in (args.reference, args.image):
        file = path if path.is_absolute() else ctx.cwd / path
        try:
            pictures.append(file.read_bytes())
        except OSError as exc:
            ctx.complain(f"sim-mirror compare: {file}: {exc.strerror or exc}")
            return UNCOMPARED
    try:
        image = decode(pictures[1])
        size = (image.width / args.scale, image.height / args.scale)
        done = compare(
            pictures[0],
            image,
            size=size,
            masks=args.mask,
            tolerance=args.tolerance,
            threshold_pct=args.threshold,
        )
    except PictureUnreadable as exc:
        ctx.complain(f"sim-mirror compare: {exc}")
        return UNCOMPARED
    report = done.comparison.to_json()
    if args.diff is not None:
        diff = args.diff if args.diff.is_absolute() else ctx.cwd / args.diff
        diff.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(diff, done.picture())
        report["diff"] = str(diff)
    if args.json:
        ctx.say(json.dumps(report, indent=1))
    else:
        ctx.say(done.comparison.line())
        for line in done.comparison.box_lines():
            ctx.say(line)
        if args.diff is not None:
            ctx.say(f"diff: {report['diff']}")
    return 0 if done.comparison.passed else 1
