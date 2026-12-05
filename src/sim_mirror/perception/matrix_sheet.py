# SPDX-License-Identifier: Apache-2.0
"""A contact sheet of a `sim_matrix` sweep: each cell's picture in a grid, captioned with the cell's settings and what
became of it, so a person sees at a glance the one orientation or text size where a screen breaks.

Pictures of different shapes -- portrait and landscape -- share the grid: each is fitted inside the same square tile,
so none is cropped. A cell whose steps failed, or that has no picture, is framed in red.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from sim_mirror.perception.compare import PictureUnreadable, decode

#: The square each picture is fitted in, in pixels.
TILE = 220
#: The most tiles across.
COLUMNS = 4
CAPTION_HEIGHT = 30
GAP = 8
BACKGROUND = "#1c1c1e"
TILE_BACKGROUND = "#2c2c2e"
TEXT = "#f2f2f7"
MUTED = "#8e8e93"
FAILED = "#ff3b30"


@dataclass(frozen=True)
class Tile:
    """One cell on the sheet: its picture, if it has one, and two lines under it."""

    picture: bytes | None
    title: str
    note: str
    failed: bool = False


def matrix_sheet(tiles: Sequence[Tile], *, columns: int = COLUMNS, tile: int = TILE) -> bytes:
    """A PNG of the tiles in rows of at most `columns`."""
    across = max(1, min(columns, len(tiles)))
    rows = max(1, -(-len(tiles) // across))
    sheet = Image.new("RGB", (GAP + across * (tile + GAP), GAP + rows * (tile + CAPTION_HEIGHT + GAP)), BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for number, cell in enumerate(tiles):
        left = GAP + (number % across) * (tile + GAP)
        top = GAP + (number // across) * (tile + CAPTION_HEIGHT + GAP)
        draw.rectangle((left, top, left + tile - 1, top + tile - 1), fill=TILE_BACKGROUND)
        fitted = _fitted(cell.picture, tile)
        if fitted is None:
            draw.text((left + 8, top + tile // 2 - 6), "no picture", fill=MUTED, font=font)
        else:
            sheet.paste(fitted, (left + (tile - fitted.width) // 2, top + (tile - fitted.height) // 2))
        if cell.failed or fitted is None:
            draw.rectangle((left, top, left + tile - 1, top + tile - 1), outline=FAILED, width=3)
        draw.text((left, top + tile + 3), _cut(cell.title, tile), fill=TEXT, font=font)
        draw.text((left, top + tile + 16), _cut(cell.note, tile), fill=FAILED if cell.failed else MUTED, font=font)
    out = BytesIO()
    sheet.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _fitted(picture: bytes | None, tile: int) -> Image.Image | None:
    if picture is None:
        return None
    try:
        image = decode(picture)
    except PictureUnreadable:
        return None
    factor = min(tile / image.width, tile / image.height)
    size = (max(1, round(image.width * factor)), max(1, round(image.height * factor)))
    return image.resize(size, Image.Resampling.LANCZOS)


def _cut(text: str, width: int) -> str:
    """Text cut to fit `width` pixels in the default font, about 6 pixels a character."""
    room = max(4, width // 6)
    return text if len(text) <= room else text[: room - 3] + "..."
