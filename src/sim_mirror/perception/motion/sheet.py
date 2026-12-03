# SPDX-License-Identifier: Apache-2.0
"""A contact sheet of a motion capture: the pictures that show what the report says, side by side, as evidence.

`pick` chooses at most `PICKS` pictures, the ones a reader needs first: each failed check's picture and the one before
it, each jump and the picture before, the first hitch and the change that ended it, then the first and last pictures,
then pictures spread evenly through the motion. `contact_sheet` lays them out in rows, each captioned with its number,
its time and why it was picked, with every tracked region outlined where its content was then.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from sim_mirror.perception.motion.analysis import Motion, ms
from sim_mirror.perception.motion.checks import Verdict
from sim_mirror.perception.motion.frames import FORMATS, PictureUnreadable, Rect

#: The most pictures on a sheet.
PICKS = 12
COLUMNS = 6
THUMB_WIDTH = 160
CAPTION_HEIGHT = 28
GAP = 6
#: Region outlines, in turn.
COLOURS = ("#ff3b30", "#0a84ff", "#30d158", "#ff9f0a")
BACKGROUND = "#1c1c1e"
TEXT = "#f2f2f7"


@dataclass(frozen=True)
class Picked:
    """A picture on the sheet: which, and why."""

    frame: int
    why: str


def pick(motion: Motion, verdicts: Sequence[Verdict], limit: int = PICKS) -> list[Picked]:
    """The pictures worth showing, in the order taken, at most `limit`."""
    wanted: dict[int, str] = {}

    def want(frame: int | None, why: str) -> None:
        if frame is not None and 0 <= frame < motion.frames and frame not in wanted and len(wanted) < limit:
            wanted[frame] = why

    for verdict in verdicts:
        if verdict.passed is False and verdict.frame is not None:
            want(verdict.frame - 1, "before")
            want(verdict.frame, f"{verdict.check.kind} failed")
    for jump in motion.jumps:
        want(jump.frame - 1, "before")
        want(jump.frame, "jump")
    hitches = motion.hitches
    if hitches:
        hitch = hitches[0]
        want(hitch.frame, "hold began")
        ended = next((index for index in range(hitch.frame + 1, motion.frames) if motion.changed(index)), None)
        want(ended, "hold ended")
    want(0, "first")
    want(motion.frames - 1, "last")
    moving = [index for run in motion.runs for index in range(run.first - 1, run.last + 1)]
    if moving:
        room = max(1, limit - len(wanted))
        for step in range(room):
            want(moving[round(step * (len(moving) - 1) / max(1, room - 1))], "moving")
    return [Picked(frame, wanted[frame]) for frame in sorted(wanted)]


def contact_sheet(
    pictures: Sequence[bytes],
    picked: Sequence[Picked],
    motion: Motion,
    *,
    columns: int = COLUMNS,
    thumb_width: int = THUMB_WIDTH,
) -> bytes:
    """A PNG of the picked pictures -- `pictures` being every picture of the capture, in order -- each captioned and
    with each tracked region outlined where its content was. Raises `frames.PictureUnreadable`."""
    thumbs = [_thumb(pictures[choice.frame], thumb_width) for choice in picked]
    height = max(thumb.size[1] for thumb in thumbs)
    across = min(columns, len(thumbs))
    rows = -(-len(thumbs) // across)
    sheet = Image.new(
        "RGB",
        (GAP + across * (thumb_width + GAP), GAP + rows * (height + CAPTION_HEIGHT + GAP)),
        BACKGROUND,
    )
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for number, (choice, thumb) in enumerate(zip(picked, thumbs, strict=True)):
        left = GAP + (number % across) * (thumb_width + GAP)
        top = GAP + (number // across) * (height + CAPTION_HEIGHT + GAP)
        sheet.paste(thumb, (left, top))
        factor = thumb.size[0] / motion.size[0] if motion.size[0] else 1.0
        for colour, region in zip(COLOURS, motion.regions.values(), strict=False):
            if region.unfollowed:
                continue
            dx, dy = region.path[choice.frame]
            rect = Rect(region.rect.x + dx, region.rect.y + dy, region.rect.w, region.rect.h).scaled(
                motion.scale * factor
            )
            draw.rectangle(
                (left + rect.x, top + rect.y, left + rect.x + rect.w - 1, top + rect.y + rect.h - 1),
                outline=colour,
                width=2,
            )
        at = ms(motion.times[choice.frame] - motion.times[0])
        draw.text((left, top + height + 2), f"#{choice.frame} +{at}ms", fill=TEXT, font=font)
        draw.text((left, top + height + 14), choice.why, fill=TEXT, font=font)
    out = BytesIO()
    sheet.save(out, format="PNG", optimize=True)
    return out.getvalue()


def _thumb(data: bytes, width: int) -> Image.Image:
    try:
        with Image.open(BytesIO(data), formats=FORMATS) as image:
            picture = image.convert("RGB")
    except (OSError, ValueError) as exc:
        raise PictureUnreadable(f"a picture could not be decoded: {exc}") from exc
    height = max(1, round(picture.size[1] * width / picture.size[0]))
    return picture.resize((width, height), Image.Resampling.BILINEAR)
