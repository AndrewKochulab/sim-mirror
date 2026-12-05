# SPDX-License-Identifier: Apache-2.0
"""Two pictures of one screen compared as a person would: `sim_compare`, `sim_matrix`'s cell-to-cell diffs and
`sim_mirror.api.compare_images` all read them here.

Both pictures are brought to the same size -- the points the compared picture shows, so a baseline taken at another
width or a design exported at 3x compares all the same -- smoothed by a pixel to absorb JPEG ringing and resampling,
and turned to CIE L*a*b* (`PIL.ImageCms`; YCbCr, scaled the same way, where Pillow was built without Little CMS). A
pixel **differs** where the colour difference between them, ΔE76, is more than `tolerance`: about 2 is the smallest a
person notices side by side, so the default leaves room for compression and anti-aliasing without letting a moved
label or a changed colour through. Parts of the screen left out (`masks`: a clock, a caret, an avatar) are painted the
same in both before anything is measured, and are not counted.

What is answered: the share of the compared pixels that differ, whether that is within `threshold_pct`, the largest ΔE
seen, and the boxes around the areas that differ -- in points, largest first -- found by marking every `CELL` square
with more than `CELL_SHARE` of its pixels differing, joining marked squares that touch, and
leaving out specks of fewer than `BOX_MIN_PIXELS`. Pictures of different shapes
(a portrait baseline and a landscape screen) are not compared pixel by pixel: the answer fails and says why.

`Compared.picture` draws the evidence: the reference, the picture compared and a heat map of where they differ, side
by side, with the boxes outlined and the masks hatched.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageMath

#: ΔE76 above which a pixel differs: past JPEG noise at a screenshot's quality, below a changed colour or glyph.
DEFAULT_TOLERANCE = 6.0
TOLERANCE_BOUNDS = (0.5, 100.0)
#: The share of pixels, in percent, that may differ for a comparison to pass.
DEFAULT_THRESHOLD_PCT = 0.01
THRESHOLD_BOUNDS = (0.0, 100.0)
#: How far two pictures' width-to-height may differ, as a share, and still be compared pixel by pixel.
SHAPE_SLACK = 0.02
#: The longest side, in pixels, a comparison works at: a picture larger than that in points is shrunk first.
WORK_SIDE = 1600
#: The squares, in working pixels, the differing areas are found by, and the share of a square's pixels that marks it.
CELL = 8
CELL_SHARE = 0.02
#: The fewest differing pixels an area needs to be listed: fewer is a speck of resampling, still counted in the share.
BOX_MIN_PIXELS = 16
#: The most boxes an answer lists; the rest are counted.
BOXES_MAX = 12
#: The widest each panel of the evidence picture is drawn.
PANEL_WIDTH = 360
#: What a pixel's L* is scaled by in Pillow's 8-bit Lab, so a difference in it is in L* units once divided.
L_SCALE = 2.55
#: The grey both pictures are painted where a mask leaves them out.
MASKED = (128, 128, 128)
BACKGROUND = "#1c1c1e"
TEXT = "#f2f2f7"
OUTLINE = "#ff2d95"
HEAT = (255, 59, 48)
TITLE_HEIGHT = 18
GAP = 6

#: A rectangle in points: left, top, width and height.
Rect = tuple[float, float, float, float]


class PictureUnreadable(ValueError):
    """A picture that could not be decoded as a PNG or a JPEG."""


@dataclass(frozen=True)
class Box:
    """An area that differs, in points, and the share of its pixels that do."""

    x: float
    y: float
    w: float
    h: float
    changed_pct: float

    def to_json(self) -> dict[str, float]:
        return {
            "x": round(self.x, 1),
            "y": round(self.y, 1),
            "w": round(self.w, 1),
            "h": round(self.h, 1),
            "changed_pct": round(self.changed_pct, 1),
        }


@dataclass(frozen=True)
class Comparison:
    """What a comparison found."""

    #: The size compared at, in points.
    size: tuple[float, float]
    changed_pct: float
    threshold_pct: float
    tolerance: float
    passed: bool
    #: The largest colour difference seen, ΔE76.
    max_delta: float
    #: The share of the picture left out by masks, in percent.
    masked_pct: float
    boxes: tuple[Box, ...] = ()
    #: How many more boxes there were than `BOXES_MAX`.
    more_boxes: int = 0
    #: Why the pictures were not compared pixel by pixel -- their shapes differ -- else None.
    shape: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "changed_pct": round(self.changed_pct, 3),
            "threshold_pct": self.threshold_pct,
            "tolerance": self.tolerance,
            "max_delta": round(self.max_delta, 1),
            "masked_pct": round(self.masked_pct, 2),
            "size_pt": [round(self.size[0], 1), round(self.size[1], 1)],
            "boxes": [box.to_json() for box in self.boxes],
            "more_boxes": self.more_boxes,
            "shape": self.shape,
        }

    def line(self) -> str:
        """The comparison in one line, as an agent reads it."""
        if self.shape is not None:
            return f"FAIL: not compared: {self.shape}"
        verdict = "pass" if self.passed else "FAIL"
        said = (
            f"{verdict}: {self.changed_pct:.3g}% of pixels differ (limit {self.threshold_pct:g}%, ΔE over "
            f"{self.tolerance:g}; largest ΔE {self.max_delta:.0f})"
        )
        if self.masked_pct:
            said += f", {self.masked_pct:.1f}% masked"
        return said

    def box_lines(self) -> list[str]:
        lines = [
            f"  differs at x {box.x:.0f} y {box.y:.0f} w {box.w:.0f} h {box.h:.0f} pt ({box.changed_pct:.0f}% of it)"
            for box in self.boxes
        ]
        if self.more_boxes:
            lines.append(f"  and {self.more_boxes} smaller area{'s' if self.more_boxes != 1 else ''}")
        return lines


@dataclass(frozen=True)
class Compared:
    """A comparison and the pictures it was made from, at the size it was made at."""

    comparison: Comparison
    reference: Image.Image
    actual: Image.Image
    #: 255 where a pixel differs.
    changed: Image.Image
    #: How strongly each pixel differs: 0 where it does not, else from half to all of 255 as its ΔE grows.
    heat: Image.Image
    #: Working pixels per point.
    scale: float
    masks: tuple[Rect, ...] = field(default=())

    def picture(self, *, panel_width: int = PANEL_WIDTH) -> bytes:
        """A PNG of the reference, the picture compared and where they differ, side by side."""
        width, height = self.actual.size
        factor = min(1.0, panel_width / width)
        size = (max(1, round(width * factor)), max(1, round(height * factor)))
        grey = Image.eval(self.actual.convert("L"), lambda value: 40 + value * 90 // 255).convert("RGB")
        red = Image.new("RGB", self.actual.size, HEAT)
        heat = Image.composite(red, grey, self.heat)
        panels = [self.reference, self.actual, heat]
        titles = ["reference", "compared", _heat_title(self.comparison)]
        sheet = Image.new("RGB", (GAP + 3 * (size[0] + GAP), GAP + TITLE_HEIGHT + size[1] + GAP), BACKGROUND)
        draw = ImageDraw.Draw(sheet)
        font = ImageFont.load_default()
        per_point = self.scale * factor
        for number, (panel, title) in enumerate(zip(panels, titles, strict=True)):
            left, top = GAP + number * (size[0] + GAP), GAP + TITLE_HEIGHT
            sheet.paste(panel.resize(size, Image.Resampling.BILINEAR), (left, top))
            draw.text((left, GAP), title, fill=TEXT, font=font)
            for x, y, w, h in self.masks:
                _hatch(draw, left + x * per_point, top + y * per_point, w * per_point, h * per_point)
            if number:
                for box in self.comparison.boxes:
                    draw.rectangle(
                        (
                            left + box.x * per_point - 1,
                            top + box.y * per_point - 1,
                            left + (box.x + box.w) * per_point,
                            top + (box.y + box.h) * per_point,
                        ),
                        outline=OUTLINE,
                        width=2,
                    )
        out = BytesIO()
        sheet.save(out, format="PNG", optimize=True)
        return out.getvalue()


def _heat_title(comparison: Comparison) -> str:
    if comparison.shape is not None:
        return "not compared: shapes differ"
    return f"{comparison.changed_pct:.3g}% differ ({'pass' if comparison.passed else 'FAIL'})"


def _hatch(draw: ImageDraw.ImageDraw, x: float, y: float, w: float, h: float) -> None:
    draw.rectangle((x, y, x + w, y + h), outline=TEXT, width=1)
    step = 6
    for offset in range(0, round(w + h), step):
        start = (x + max(0.0, offset - h), y + min(h, float(offset)))
        end = (x + min(w, float(offset)), y + max(0.0, offset - w))
        draw.line((start, end), fill=TEXT, width=1)


def decode(data: bytes) -> Image.Image:
    """A PNG or a JPEG as RGB pixels; transparency is laid on white, as a design export's is meant to be seen."""
    try:
        with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as opened:
            opened.load()
            if opened.mode in ("RGBA", "LA", "P", "PA"):
                flat = Image.new("RGBA", opened.size, (255, 255, 255, 255))
                flat.alpha_composite(opened.convert("RGBA"))
                return flat.convert("RGB")
            return opened.convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise PictureUnreadable(f"the picture could not be decoded as a PNG or a JPEG: {exc}") from None


def _transform() -> Callable[[Image.Image], Image.Image]:
    """sRGB to Lab through Little CMS -- or, where Pillow was built without it, to YCbCr, which separates brightness
    from colour the same way and is measured on the same scale."""
    try:
        from PIL import ImageCms

        built = ImageCms.buildTransform(ImageCms.createProfile("sRGB"), ImageCms.createProfile("LAB"), "RGB", "LAB")
    except (ImportError, OSError, ValueError):
        return lambda image: image.convert("YCbCr")

    def lab(image: Image.Image) -> Image.Image:
        converted = ImageCms.applyTransform(image, built)
        assert converted is not None, "a transform not made in place answers its picture"
        return converted

    return lab


#: How a picture is turned to Lab: built once, the first time it is asked for.
_TO_LAB: list[Callable[[Image.Image], Image.Image]] = []


def to_lab(image: Image.Image) -> Image.Image:
    if not _TO_LAB:
        _TO_LAB.append(_transform())
    return _TO_LAB[0](image)


def compare(
    reference: bytes | Image.Image,
    actual: bytes | Image.Image,
    *,
    size: tuple[float, float] | None = None,
    masks: Sequence[Rect] = (),
    tolerance: float = DEFAULT_TOLERANCE,
    threshold_pct: float = DEFAULT_THRESHOLD_PCT,
) -> Compared:
    """Compare `actual` with `reference`. `size` is the points `actual` shows -- its pixels when left out -- and
    `masks` are rectangles in those points. Raises `PictureUnreadable`."""
    ref = reference if isinstance(reference, Image.Image) else decode(reference)
    act = actual if isinstance(actual, Image.Image) else decode(actual)
    points = size if size is not None else (float(act.width), float(act.height))
    scale = min(1.0, WORK_SIDE / max(points)) if max(points) > 0 else 1.0
    work = (max(1, round(points[0] * scale)), max(1, round(points[1] * scale)))
    shape = _shape(reference=ref.size, compared=points)
    ref = ref.convert("RGB").resize(work, Image.Resampling.LANCZOS)
    act = act.convert("RGB").resize(work, Image.Resampling.LANCZOS)
    mask = Image.new("L", work, 0)
    if masks:
        drawn = ImageDraw.Draw(mask)
        for x, y, w, h in masks:
            drawn.rectangle((x * scale, y * scale, (x + w) * scale - 1, (y + h) * scale - 1), fill=255)
        flat = Image.new("RGB", work, MASKED)
        ref, act = Image.composite(flat, ref, mask), Image.composite(flat, act, mask)
    masked = mask.histogram()[255]
    total = work[0] * work[1]
    smooth = ImageFilter.BoxBlur(1)
    one, two = to_lab(ref.filter(smooth)).split(), to_lab(act.filter(smooth)).split()
    squared = ImageMath.lambda_eval(
        lambda a: (
            a["float"](a["l1"] - a["l2"]) * a["float"](a["l1"] - a["l2"]) / (L_SCALE * L_SCALE)
            + a["float"](a["a1"] - a["a2"]) * a["float"](a["a1"] - a["a2"])
            + a["float"](a["b1"] - a["b2"]) * a["float"](a["b1"] - a["b2"])
        ),
        l1=one[0],
        a1=one[1],
        b1=one[2],
        l2=two[0],
        a2=two[1],
        b2=two[2],
    )
    limit = tolerance * tolerance
    changed = ImageMath.lambda_eval(lambda a: a["convert"]((a["e"] > limit) * 255, "L"), e=squared)
    heat = ImageMath.lambda_eval(
        lambda a: a["convert"](a["min"](a["e"] * (127 / (16 * limit)) + 128, 255.0) * (a["e"] > limit), "L"), e=squared
    )
    differing = changed.histogram()[255]
    counted = total - masked
    changed_pct = 100.0 * differing / counted if counted else 0.0
    biggest = squared.getextrema()[1]
    boxes = _boxes(changed, scale)
    comparison = Comparison(
        size=points,
        changed_pct=changed_pct,
        threshold_pct=threshold_pct,
        tolerance=tolerance,
        passed=shape is None and changed_pct <= threshold_pct,
        max_delta=math.sqrt(float(biggest)) if isinstance(biggest, int | float) else 0.0,
        masked_pct=100.0 * masked / total,
        boxes=tuple(boxes[:BOXES_MAX]),
        more_boxes=max(0, len(boxes) - BOXES_MAX),
        shape=shape,
    )
    return Compared(comparison, ref, act, changed, heat, scale, tuple(masks))


def _shape(*, reference: tuple[int, int], compared: tuple[float, float]) -> str | None:
    """Why two pictures of these sizes are not compared pixel by pixel -- their shapes differ -- else None."""
    if not reference[1] or not compared[1]:
        return "a picture has no height"
    ratio = (reference[0] / reference[1]) / (compared[0] / compared[1])
    if abs(ratio - 1) <= SHAPE_SLACK:
        return None
    return (
        f"the reference is {reference[0]}x{reference[1]}px and the picture compared {compared[0]:g}x{compared[1]:g}"
        " -- they are not the same shape (another orientation, region or device?)"
    )


def _boxes(changed: Image.Image, scale: float) -> list[Box]:
    """The areas that differ, in points, largest first."""
    grid = changed.reduce(CELL) if min(changed.size) >= CELL else changed
    across, down = grid.size
    cell_w, cell_h = changed.width / across, changed.height / down
    values = grid.tobytes()
    marked = {index for index, value in enumerate(values) if value > 255 * CELL_SHARE}
    found: list[Box] = []
    while marked:
        start = marked.pop()
        group, todo = [start], [start]
        while todo:
            cell = todo.pop()
            column, row = cell % across, cell // across
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    x, y = column + dx, row + dy
                    neighbour = y * across + x
                    if 0 <= x < across and 0 <= y < down and neighbour in marked:
                        marked.discard(neighbour)
                        group.append(neighbour)
                        todo.append(neighbour)
        columns = [cell % across for cell in group]
        rows = [cell // across for cell in group]
        area = (
            math.floor(min(columns) * cell_w),
            math.floor(min(rows) * cell_h),
            min(changed.width, math.ceil((max(columns) + 1) * cell_w)),
            min(changed.height, math.ceil((max(rows) + 1) * cell_h)),
        )
        part = changed.crop(area)
        tight = part.getbbox() or (0, 0, part.width, part.height)
        left, top = area[0] + tight[0], area[1] + tight[1]
        width, height = tight[2] - tight[0], tight[3] - tight[1]
        inside = part.crop(tight).histogram()[255]
        if inside < BOX_MIN_PIXELS:
            continue
        found.append(
            Box(left / scale, top / scale, width / scale, height / scale, 100.0 * inside / max(1, width * height))
        )
    return sorted(found, key=lambda box: box.w * box.h, reverse=True)


def compare_images(
    reference: bytes,
    actual: bytes,
    *,
    size: tuple[float, float] | None = None,
    masks: Sequence[Rect] = (),
    tolerance: float = DEFAULT_TOLERANCE,
    threshold_pct: float = DEFAULT_THRESHOLD_PCT,
) -> tuple[dict[str, Any], bytes]:
    """A host's own pictures compared as `sim_compare` compares the screen: its report -- ``passed``, ``changed_pct``,
    ``boxes`` in points and the rest -- and a PNG of the reference, `actual` and a heat map of the differences, side by
    side. `size` is the points `actual` shows, its pixels when left out; `masks` are ``(x, y, w, h)`` in those points.
    Raises `ValueError` for a picture that is not a PNG or a JPEG, or for a tolerance or threshold out of bounds."""
    if not TOLERANCE_BOUNDS[0] <= tolerance <= TOLERANCE_BOUNDS[1]:
        raise ValueError(f"tolerance is from {TOLERANCE_BOUNDS[0]:g} to {TOLERANCE_BOUNDS[1]:g}")
    if not THRESHOLD_BOUNDS[0] <= threshold_pct <= THRESHOLD_BOUNDS[1]:
        raise ValueError(f"threshold_pct is from {THRESHOLD_BOUNDS[0]:g} to {THRESHOLD_BOUNDS[1]:g}")
    done = compare(reference, actual, size=size, masks=masks, tolerance=tolerance, threshold_pct=threshold_pct)
    return done.comparison.to_json(), done.picture()
