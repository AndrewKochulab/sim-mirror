# SPDX-License-Identifier: Apache-2.0
"""Following a part of the screen from picture to picture: where its content went, in pixels.

The content a region holds in the first picture is its template. In each later picture the tracker looks for the
place the template fits best -- the least mean difference in brightness, block matching -- near where the content
was going: where it was, moved on by as much as it moved last time. It looks coarsely first, on pictures halved, out
to `REACH` halved pixels each way, then exactly around the best of those, and then between pixels, by fitting a
parabola through the fit on either side. A template that fits poorly -- worse than half its own contrast, the mean
difference of its pixels from their mean, or than `LOST` -- is looked for again three times as far out: a mostly
blank template fits blank screen moderately well, and must not be taken for found there. One that fits nowhere near
(`LOST`) keeps its place, and the fit says so.

Of places that fit equally well the nearest wins, so a region of flat colour -- which fits anywhere -- stays where it
was rather than wandering. Pure Pillow: each try is a crop, a difference and a mean, all in C.
"""

from __future__ import annotations

from dataclasses import dataclass

from PIL import Image, ImageChops, ImageStat

from sim_mirror.perception.motion.frames import Rect

#: How far the coarse look reaches each way, in halved pixels: 2 x 10 full pixels a picture, about 33 points on a phone
#: measured at 240 pixels across -- 2000 points a second at 60 pictures a second.
REACH = 10
#: How far the exact look reaches around the coarse one's best, in pixels.
FINE = 2
#: A mean difference, of 255, past which the template is taken to fit nowhere near.
LOST = 40.0
#: A mean difference at or under which the predicted place is taken without looking further.
SURE = 0.5
#: The share of a template's own contrast a fit may be off by before it is looked for further out, and the least
#: difference that ever counts as poor.
POOR = 0.5
POOR_FLOOR = 4.0


@dataclass(frozen=True)
class Place:
    """Where the template fits best in a picture -- its top-left corner in pixels -- and how badly: its mean
    difference in brightness there, of 255."""

    x: float
    y: float
    error: float


def _offsets(reach: int, step: int = 1) -> list[tuple[int, int]]:
    """Every offset within `reach` each way, nearest first, so the nearest of equally good fits wins."""
    span = range(-reach, reach + 1, step)
    return sorted(((dx, dy) for dx in span for dy in span), key=lambda d: (d[0] * d[0] + d[1] * d[1], d[1], d[0]))


class Tracker:
    """One region's content, followed through pictures of one size."""

    def __init__(self, first: Image.Image, rect: Rect) -> None:
        box = rect.box(*first.size)
        if box is None:
            raise ValueError("the region is outside the picture")
        self.template = first.crop(box)
        self.half = self.template.reduce(2) if min(self.template.size) >= 4 else self.template
        mean = ImageStat.Stat(self.template).mean[0]
        spread = ImageChops.difference(self.template, Image.new("L", self.template.size, round(mean)))
        #: A fit worse than this is looked for further out.
        self.poor = min(LOST, max(POOR_FLOOR, POOR * ImageStat.Stat(spread).mean[0]))
        self.start = (float(box[0]), float(box[1]))
        self._at = self.start
        self._velocity = (0.0, 0.0)

    @property
    def size(self) -> tuple[int, int]:
        return self.template.size

    def _fits(self, image: Image.Image, template: Image.Image, x: int, y: int) -> float | None:
        """The mean difference with the template's top-left at (x, y); None where it would not be wholly inside."""
        width, height = template.size
        if x < 0 or y < 0 or x + width > image.size[0] or y + height > image.size[1]:
            return None
        window = image.crop((x, y, x + width, y + height))
        return float(ImageStat.Stat(ImageChops.difference(window, template)).mean[0])

    def _best(
        self, image: Image.Image, template: Image.Image, centre: tuple[int, int], offsets: list[tuple[int, int]]
    ) -> tuple[int, int, float] | None:
        best: tuple[int, int, float] | None = None
        for dx, dy in offsets:
            x, y = centre[0] + dx, centre[1] + dy
            error = self._fits(image, template, x, y)
            if error is not None and (best is None or error < best[2]):
                best = (x, y, error)
        return best

    def _search(self, image: Image.Image, half: Image.Image, centre: tuple[int, int], reach: int) -> Place | None:
        coarse_template = self.half
        factor = self.template.size[0] / coarse_template.size[0]
        coarse_centre = (round(centre[0] / factor), round(centre[1] / factor))
        step = 1 if reach <= REACH else 2
        coarse = self._best(half if factor != 1 else image, coarse_template, coarse_centre, _offsets(reach, step))
        if coarse is None:
            return None
        guess = (round(coarse[0] * factor), round(coarse[1] * factor))
        fine = self._best(image, self.template, guess, _offsets(FINE + step - 1))
        # A coarse place inside the halved picture has its full-size place, or one beside it, inside the picture.
        assert fine is not None
        x, y, error = fine
        return Place(x + self._between(image, x, y, 1, 0, error), y + self._between(image, x, y, 0, 1, error), error)

    def _between(self, image: Image.Image, x: int, y: int, dx: int, dy: int, here: float) -> float:
        """How far between pixels the best fit is along one axis, from a parabola through its neighbours' fits."""
        before = self._fits(image, self.template, x - dx, y - dy)
        after = self._fits(image, self.template, x + dx, y + dy)
        if before is None or after is None:
            return 0.0
        curve = before - 2 * here + after
        if curve <= 0:
            return 0.0
        return max(-0.5, min(0.5, (before - after) / (2 * curve)))

    def follow(self, image: Image.Image, half: Image.Image | None = None) -> Place:
        """Where the template fits best in this picture, which comes after the last one followed. `half` is the
        picture halved (``image.reduce(2)``), when the caller already has it."""
        predicted = (round(self._at[0] + self._velocity[0]), round(self._at[1] + self._velocity[1]))
        sure = self._fits(image, self.template, *predicted)
        if sure is not None and sure <= SURE:
            place = Place(float(predicted[0]), float(predicted[1]), sure)
        else:
            halved = half if half is not None else image.reduce(2)
            place = self._search(image, halved, predicted, REACH) or Place(*self._at, LOST + 1)
            if place.error > self.poor:
                wider = self._search(image, halved, predicted, REACH * 3)
                if wider is not None and wider.error < place.error:
                    place = wider
        if place.error > LOST:
            # Nowhere near: keep the last place, and say how badly it fits there.
            return Place(*self._at, place.error)
        self._velocity = (place.x - self._at[0], place.y - self._at[1])
        self._at = (place.x, place.y)
        return place
