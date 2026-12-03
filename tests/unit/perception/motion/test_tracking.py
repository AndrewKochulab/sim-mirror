# SPDX-License-Identifier: Apache-2.0
"""Following a region's content from picture to picture: near where it was going, coarse then exact, between
pixels, and kept in place when it fits nowhere."""

from __future__ import annotations

import random

import pytest
from PIL import Image, ImageDraw

from sim_mirror.perception.motion.frames import Rect
from sim_mirror.perception.motion.tracking import LOST, Tracker


def textured(dx: int = 0, dy: int = 0, *, size: tuple[int, int] = (160, 200)) -> Image.Image:
    """A white picture with a textured block whose top-left is at (40 + dx, 60 + dy)."""
    image = Image.new("L", size, 255)
    draw = ImageDraw.Draw(image)
    for n in range(6):
        draw.rectangle((40 + dx + 8 * n, 60 + dy, 44 + dx + 8 * n, 70 + dy + 3 * n), fill=20 + 35 * n)
    return image


BLOCK = Rect(36, 56, 56, 34)


def test_a_region_outside_the_picture_cannot_be_followed() -> None:
    with pytest.raises(ValueError, match="outside"):
        Tracker(textured(), Rect(500, 500, 10, 10))


def test_content_that_stays_is_found_where_it_was_without_looking_further() -> None:
    tracker = Tracker(textured(), BLOCK)
    place = tracker.follow(textured())
    assert (place.x, place.y, place.error) == (36.0, 56.0, 0.0) and tracker.size == (56, 34)


def test_content_moving_steadily_is_followed_to_the_pixel() -> None:
    tracker = Tracker(textured(), BLOCK)
    places = [tracker.follow(textured(0, 6 * step)) for step in range(1, 8)]
    assert [(p.x, round(p.y)) for p in places] == [(36.0, 56 + 6 * step) for step in range(1, 8)]
    assert all(place.error < 1 for place in places)


def test_a_fast_move_past_the_coarse_reach_is_found_further_out() -> None:
    tracker = Tracker(textured(), BLOCK)
    place = tracker.follow(textured(0, 50))
    assert round(place.y) == 106 and place.error < LOST


def test_content_that_changed_past_recognising_keeps_its_place_and_says_how_badly_it_fits() -> None:
    tracker = Tracker(textured(), BLOCK)
    noise = random.Random(7)
    other = Image.new("L", (160, 200))
    other.putdata([noise.randrange(256) for _ in range(160 * 200)])
    place = tracker.follow(other)
    assert (place.x, place.y) == (36.0, 56.0) and place.error > LOST


def test_flat_colour_stays_put_rather_than_wandering() -> None:
    flat = Image.new("L", (100, 100), 128)
    tracker = Tracker(flat, Rect(20, 20, 30, 30))
    place = tracker.follow(flat)
    assert (place.x, place.y) == (20.0, 20.0)


def test_a_tiny_region_is_looked_for_at_full_size() -> None:
    image = Image.new("L", (40, 40), 255)
    ImageDraw.Draw(image).rectangle((10, 10, 11, 11), fill=0)
    moved = Image.new("L", (40, 40), 255)
    ImageDraw.Draw(moved).rectangle((13, 10, 14, 11), fill=0)
    tracker = Tracker(image, Rect(9, 9, 3, 3))
    assert tracker.half is tracker.template
    assert round(tracker.follow(moved).x) == 12


def test_a_region_at_the_edge_is_followed_without_looking_outside_the_picture() -> None:
    image = textured(-40, -60, size=(60, 40))
    tracker = Tracker(image, Rect(0, 0, 30, 20))
    place = tracker.follow(textured(-38, -60, size=(60, 40)))
    assert round(place.x) == 2 and place.error < 1


def test_a_place_predicted_off_the_picture_with_nothing_near_keeps_the_last() -> None:
    tracker = Tracker(textured(), BLOCK)
    tracker._velocity = (5000.0, 0.0)
    place = tracker.follow(textured())
    assert (place.x, place.y) == (36.0, 56.0) and place.error > LOST


def test_between_pixels_is_found_from_the_fits_either_side() -> None:
    sharp = Image.new("L", (200, 60), 255)
    ImageDraw.Draw(sharp).rectangle((80, 20, 120, 40), fill=0)
    tracker = Tracker(sharp, Rect(70, 10, 60, 40))
    half_step = sharp.resize((400, 60), Image.Resampling.BILINEAR).transform(
        (400, 60), Image.Transform.AFFINE, (1, 0, -1, 0, 1, 0), Image.Resampling.BILINEAR
    )
    place = tracker.follow(half_step.resize((200, 60), Image.Resampling.BILINEAR))
    assert 70 < place.x < 71.0
