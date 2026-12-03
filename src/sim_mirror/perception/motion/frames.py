# SPDX-License-Identifier: Apache-2.0
"""Pictures of the screen as motion is measured from them: grey, small, with the parts left out painted flat.

A picture is decoded once, turned grey, and kept at the size it was taken -- a motion capture takes them narrow
(`core.motion`), so each holds a few tens of thousands of pixels. Two pictures are compared pixel by pixel: a pixel
counts as changed when its brightness moved by more than `LEVEL` of 255, past what JPEG noise moves it, and the share
of pixels that changed is what the analysis reads. A part of the screen left out -- a clock, a blinking caret, a
video -- is painted `FLAT` in every picture, so it never counts.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, UnidentifiedImageError

#: How far, of 255, a pixel's brightness must move to count as changed: past JPEG noise at a capture's quality.
LEVEL = 16
#: The brightness a left-out part is painted with.
FLAT = 0
#: The formats a picture may arrive in.
FORMATS = ("JPEG", "PNG")


class PictureUnreadable(ValueError):
    """A picture that could not be decoded."""


@dataclass(frozen=True)
class Rect:
    """A part of a picture, in its pixels: left, top, width and height."""

    x: float
    y: float
    w: float
    h: float

    def box(self, width: int, height: int) -> tuple[int, int, int, int] | None:
        """The rectangle as whole pixels inside a picture of this size -- ``(left, top, right, bottom)`` -- or None
        when none of it is inside."""
        left, top = max(0, round(self.x)), max(0, round(self.y))
        right, bottom = min(width, round(self.x + self.w)), min(height, round(self.y + self.h))
        if right <= left or bottom <= top:
            return None
        return left, top, right, bottom

    def scaled(self, factor: float) -> Rect:
        return Rect(self.x * factor, self.y * factor, self.w * factor, self.h * factor)


def decode(data: bytes, *, size: tuple[int, int] | None = None) -> Image.Image:
    """A picture as grey pixels, resized to `size` when it is another size. Raises `PictureUnreadable`."""
    try:
        with Image.open(BytesIO(data), formats=FORMATS) as image:
            grey = image.convert("L")
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise PictureUnreadable(f"a picture could not be decoded: {exc}") from exc
    if size is not None and grey.size != size:
        grey = grey.resize(size, Image.Resampling.BILINEAR)
    return grey


def masked(image: Image.Image, left_out: Sequence[Rect]) -> Image.Image:
    """The picture with each left-out part painted flat; the picture itself when nothing is left out."""
    if not left_out:
        return image
    painted = image.copy()
    draw = ImageDraw.Draw(painted)
    for rect in left_out:
        box = rect.box(*image.size)
        if box is not None:
            draw.rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=FLAT)
    return painted


@dataclass(frozen=True)
class Change:
    """What changed between two pictures: the share of pixels, and the box around them in pixels (None for none)."""

    share: float
    box: tuple[int, int, int, int] | None


def _changed_mask(before: Image.Image, after: Image.Image) -> Image.Image:
    return ImageChops.difference(before, after).point(lambda value: 255 if value > LEVEL else 0)


def change(before: Image.Image, after: Image.Image, within: Rect | None = None) -> Change:
    """How much changed from `before` to `after` -- two grey pictures of one size -- over all of them, or `within`
    one part. A part outside the picture has nothing in it to change."""
    if within is not None:
        box = within.box(*before.size)
        if box is None:
            return Change(0.0, None)
        before, after = before.crop(box), after.crop(box)
    mask = _changed_mask(before, after)
    pixels = mask.size[0] * mask.size[1]
    changed = mask.histogram()[255]
    return Change(changed / pixels if pixels else 0.0, mask.getbbox() if changed else None)
