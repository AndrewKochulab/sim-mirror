# SPDX-License-Identifier: Apache-2.0
"""`analyse_motion`, as a host calls it through `sim_mirror.api` with pictures it took itself."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from sim_mirror.api import analyse_motion


def screen(y: int) -> bytes:
    image = Image.new("L", (100, 200), 255)
    draw = ImageDraw.Draw(image)
    for n in range(5):
        draw.rectangle((20 + 8 * n, 40 + y, 24 + 8 * n, 48 + y + 2 * n), fill=20 + 40 * n)
        draw.rectangle((20 + 8 * n, 100 + y, 24 + 8 * n, 108 + y + 2 * n), fill=20 + 40 * n)
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


YS = [0] * 3 + [5 * n for n in range(1, 7)] + [30 - 5 * n for n in range(1, 7)] + [0] * 5


def test_a_host_s_own_pictures_are_read_and_checked_as_sim_motion_reads_them() -> None:
    said = analyse_motion(
        [(n / 60, screen(y)) for n, y in enumerate(YS)],
        scale=0.5,
        track={"header": (30, 70, 100, 40), "list": (30, 190, 100, 40)},
        ignore=[(0, 380, 200, 20)],
        expect=[{"moves_with": ["header", "list"]}, {"returns": "header"}],
        gestures=[("drag", 0.05, 0.2)],
    )
    assert said["passed"] is True and [check["passed"] for check in said["checks"]] == [True, True]
    assert said["regions"]["header"]["extent"] == [0.0, 60.0] and said["gestures"][0]["kind"] == "drag"


def test_a_malformed_check_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="check 1"):
        analyse_motion([(0.0, screen(0))], expect=[{"wobble": 1}])


def test_a_host_names_elements_by_their_bounds_and_gives_the_app_s_own_timings() -> None:
    said = analyse_motion(
        [(n / 60, screen(y)) for n, y in enumerate(YS)],
        views={"button": [(0.0, (10, 10, 40, 20)), (0.1, (10, 40, 40, 20)), (0.2, None)]},
        expect=[{"stays": "button"}, {"max_frame_ms": 20}],
        timings=[{"source": "web", "frame_ms": [16.0, 33.0]}],
    )
    assert said["regions"]["button"]["followed"] == "bounds" and said["regions"]["button"]["reads"] == 3
    assert said["timings"][0]["frame_ms"]["max"] == 33.0
    assert [check["passed"] for check in said["checks"]] == [None, False]  # gone at 0.2s: lost, so not judged


def test_an_element_never_read_is_named_but_not_followed() -> None:
    said = analyse_motion([(0.0, screen(0))], views={"button": [(0.0, None)]})
    assert said["regions"]["button"]["unfollowed"] == "it was not read on screen as the capture began"


def test_malformed_timings_are_a_value_error() -> None:
    with pytest.raises(ValueError, match="frame timings do not take"):
        analyse_motion([(0.0, screen(0))], timings=[{"fps": 60}])
