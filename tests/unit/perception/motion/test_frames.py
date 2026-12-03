# SPDX-License-Identifier: Apache-2.0
"""Pictures decoded grey, parts left out painted flat, and how much changed between two."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from sim_mirror.perception.motion.frames import FLAT, PictureUnreadable, Rect, change, decode, masked


def png(width: int = 40, height: int = 30, box: tuple[int, int, int, int] | None = None, shade: int = 0) -> bytes:
    image = Image.new("RGB", (width, height), "white")
    if box is not None:
        ImageDraw.Draw(image).rectangle(box, fill=(shade, shade, shade))
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def test_a_picture_is_decoded_grey_and_made_the_size_asked() -> None:
    grey = decode(png())
    assert grey.mode == "L" and grey.size == (40, 30)
    assert decode(png(80, 60), size=(40, 30)).size == (40, 30)
    assert decode(png(), size=(40, 30)).size == (40, 30)


def test_a_picture_that_is_not_one_is_refused() -> None:
    with pytest.raises(PictureUnreadable, match="could not be decoded"):
        decode(b"not a picture")


def test_a_rectangle_is_whole_pixels_inside_the_picture_or_none() -> None:
    assert Rect(-5, 2.4, 20, 10).box(10, 10) == (0, 2, 10, 10)
    assert Rect(50, 50, 5, 5).box(10, 10) is None
    assert Rect(1, 2, 3, 4).scaled(2) == Rect(2, 4, 6, 8)


def test_parts_left_out_are_painted_flat_and_nothing_left_out_is_the_picture_itself() -> None:
    image = decode(png())
    assert masked(image, []) is image
    painted = masked(image, [Rect(0, 0, 10, 10), Rect(100, 100, 5, 5)])
    assert painted.getpixel((5, 5)) == FLAT and painted.getpixel((20, 20)) == 255
    assert image.getpixel((5, 5)) == 255, "the picture itself is untouched"


def test_a_change_is_the_share_of_pixels_moved_past_noise_and_where() -> None:
    before = decode(png())
    after = decode(png(box=(0, 0, 9, 9)))
    whole = change(before, after)
    assert whole.share == pytest.approx(100 / 1200) and whole.box == (0, 0, 10, 10)
    assert change(before, after, Rect(0, 0, 20, 20)).share == pytest.approx(100 / 400)
    assert change(before, after, Rect(100, 100, 5, 5)).share == 0.0
    assert change(before, before) == change(before, before, Rect(0, 0, 10, 10)).__class__(0.0, None)
    faint = decode(png(box=(0, 0, 9, 9), shade=245))
    assert change(before, faint).share == 0.0, "a move under the level is noise"
