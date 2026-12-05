# SPDX-License-Identifier: Apache-2.0
"""A sweep's contact sheet: every cell's picture fitted in a tile, captioned, a failed one framed in red."""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from sim_mirror.perception.matrix_sheet import COLUMNS, GAP, TILE, Tile, _cut, matrix_sheet


def jpeg(size: tuple[int, int]) -> bytes:
    out = BytesIO()
    Image.new("RGB", size, "white").save(out, format="JPEG")
    return out.getvalue()


def test_portrait_and_landscape_share_the_grid_and_a_failure_is_framed() -> None:
    tiles = [
        Tile(jpeg((160, 348)), "1. portrait, light", "base"),
        Tile(jpeg((348, 160)), "2. landscape_left, light", "12% differs from 1"),
        Tile(None, "3. portrait, dark", "skipped: out of time", failed=True),
        Tile(b"not a picture", "4. landscape_left, dark", "unreadable"),
        Tile(jpeg((160, 348)), "5. portrait, contrast on", "a step failed", failed=True),
    ]
    with Image.open(BytesIO(matrix_sheet(tiles))) as sheet:
        assert sheet.size == (GAP + COLUMNS * (TILE + GAP), GAP + 2 * (TILE + 30 + GAP))
        left, top = GAP + 2 * (TILE + GAP), GAP
        assert sheet.convert("RGB").getpixel((left + 1, top + TILE // 2)) == (255, 59, 48)
        assert sheet.convert("RGB").getpixel((GAP + TILE // 2, GAP + TILE // 2)) == (255, 255, 255)


def test_one_tile_and_long_captions() -> None:
    with Image.open(BytesIO(matrix_sheet([Tile(jpeg((10, 10)), "x", "")]))) as sheet:
        assert sheet.size == (GAP + TILE + GAP, GAP + TILE + 30 + GAP)
    assert _cut("a" * 100, 60) == "a" * 7 + "..." and _cut("short", 220) == "short"
