# SPDX-License-Identifier: Apache-2.0
"""The contact sheet: the pictures that show what the report says, captioned, with tracked regions outlined."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from sim_mirror.perception.motion.analysis import Frame, analyse
from sim_mirror.perception.motion.checks import judge, parse
from sim_mirror.perception.motion.frames import PictureUnreadable, Rect
from sim_mirror.perception.motion.sheet import COLUMNS, THUMB_WIDTH, Picked, contact_sheet, pick

STEP = 1 / 60


def screen(y: int = 0, *, flash: bool = False) -> bytes:
    image = Image.new("RGB", (100, 200), "white")
    draw = ImageDraw.Draw(image)
    for n in range(5):
        draw.rectangle((20 + 8 * n, 40 + y, 24 + 8 * n, 48 + y + 2 * n), fill=(20 + 40 * n,) * 3)
    if flash:
        draw.rectangle((0, 120, 99, 160), fill="black")
    out = BytesIO()
    image.save(out, format="JPEG", quality=90)
    return out.getvalue()


YS = [0] * 3 + [4, 8, 8, 8, 8, 12, 16] + [16] * 30
PICTURES = [screen(y, flash=n >= 25) for n, y in enumerate(YS)]
TRACK = {"block": Rect(16, 36, 48, 28), "gone": Rect(500, 500, 5, 5)}


def read() -> tuple[object, list[object]]:
    motion = analyse([Frame(n * STEP, data) for n, data in enumerate(PICTURES)], track=TRACK)
    return motion, judge(
        motion, parse([{"stays": "block"}, {"max_hitch_ms": 50}, {"settles_within_ms": 5000}], list(TRACK))
    )


def test_the_pictures_picked_are_failures_jumps_and_hitches_first_then_the_ends_then_the_motion() -> None:
    motion, verdicts = read()
    picked = pick(motion, verdicts)  # type: ignore[arg-type]
    why = {choice.frame: choice.why for choice in picked}
    assert why[3] == "stays failed" and why[2] == "before"
    assert why[25] == "jump" and why[24] == "before"
    assert why[4] == "max_hitch_ms failed"
    assert why[0] == "first" and why[len(PICTURES) - 1] == "last"
    assert len(picked) <= 12 and [choice.frame for choice in picked] == sorted(why)
    assert len(pick(motion, verdicts, limit=3)) == 3  # type: ignore[arg-type]


def test_a_still_run_shows_its_first_and_last_pictures() -> None:
    motion = analyse([Frame(0, screen()), Frame(STEP, screen())])
    assert pick(motion, []) == [Picked(0, "first"), Picked(1, "last")]


def test_the_sheet_is_a_png_of_captioned_pictures_with_regions_outlined() -> None:
    motion, verdicts = read()
    picked = pick(motion, verdicts)  # type: ignore[arg-type]
    png = contact_sheet(PICTURES, picked, motion)  # type: ignore[arg-type]
    with Image.open(BytesIO(png)) as sheet:
        assert sheet.format == "PNG"
        assert sheet.size[0] == 6 + COLUMNS * (THUMB_WIDTH + 6)
        # The first picture's region outline, in the first colour, at its top-left corner.
        assert sheet.convert("RGB").getpixel((6 + 25, 6 + 58)) == (255, 59, 48)


def test_an_unreadable_picture_is_refused() -> None:
    motion, _ = read()
    with pytest.raises(PictureUnreadable):
        contact_sheet([b"nothing"], [Picked(0, "first")], motion)  # type: ignore[arg-type]
