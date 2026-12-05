# SPDX-License-Identifier: Apache-2.0
"""Two pictures of one screen compared as a person would: what differs, by how much, where, and the evidence."""

from __future__ import annotations

from collections.abc import Iterator
from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from sim_mirror.perception import compare as module
from sim_mirror.perception.compare import (
    BOXES_MAX,
    Box,
    Comparison,
    PictureUnreadable,
    compare,
    compare_images,
    decode,
    to_lab,
)


def screen(
    *, size: tuple[int, int] = (402, 874), mark: tuple[int, int, int, int] | None = None, colour: str = "red"
) -> Image.Image:
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    for row in range(0, size[1] - 40, 40):
        draw.rectangle((20, row + 10, 20 + (row * 7) % 300, row + 24), fill=(30, 30, 30))
    if mark is not None:
        draw.rectangle(mark, fill=colour)
    return image


def encoded(image: Image.Image, kind: str = "JPEG", **options: object) -> bytes:
    out = BytesIO()
    image.save(out, format=kind, **options)
    return out.getvalue()


@pytest.fixture(autouse=True)
def fresh_transform() -> Iterator[None]:
    module._TO_LAB.clear()
    yield
    module._TO_LAB.clear()


def test_the_same_screen_passes_whatever_width_and_quality_each_was_taken_at() -> None:
    reference = encoded(screen(), quality=90)
    later = encoded(screen().resize((1206, 2622)), quality=60)
    done = compare(reference, later, size=(402, 874), threshold_pct=0.1)
    assert done.comparison.passed is True and done.comparison.shape is None
    assert done.comparison.changed_pct <= 0.1 and done.comparison.boxes == ()
    assert done.comparison.line().startswith("pass: ")


def test_a_changed_area_fails_with_a_box_around_it_in_points() -> None:
    reference = encoded(screen(), "PNG")
    changed = encoded(screen(mark=(100, 300, 200, 330)).resize((804, 1748)), "PNG")
    comparison = compare(reference, changed, size=(402, 874)).comparison
    assert comparison.passed is False and comparison.changed_pct > 0.5
    box = comparison.boxes[0]
    assert (box.x, box.y) == pytest.approx((100, 300), abs=3) and (box.w, box.h) == pytest.approx((100, 30), abs=5)
    assert comparison.max_delta > 50
    assert comparison.line().startswith("FAIL: ") and "differs at x 98 y 299" in comparison.box_lines()[0]
    report = comparison.to_json()
    assert report["passed"] is False and report["size_pt"] == [402, 874] and report["boxes"][0]["w"] == box.w


def test_a_masked_area_is_left_out_and_counted_as_masked() -> None:
    reference = encoded(screen(), "PNG")
    changed = encoded(screen(mark=(100, 300, 200, 330)), "PNG")
    comparison = compare(reference, changed, masks=[(90, 290, 130, 50)]).comparison
    assert comparison.passed is True and comparison.changed_pct == 0 and comparison.masked_pct > 1
    assert ", 1.9% masked" in comparison.line()


def test_everything_masked_counts_nothing() -> None:
    comparison = compare(screen(size=(40, 40)), screen(size=(40, 40), mark=(0, 0, 40, 40)), masks=[(0, 0, 40, 40)])
    assert comparison.comparison.changed_pct == 0 and comparison.comparison.masked_pct == 100


def test_another_shape_is_not_compared_and_fails_saying_why() -> None:
    comparison = compare(screen(), screen(size=(874, 402))).comparison
    assert comparison.passed is False and "not the same shape" in (comparison.shape or "")
    assert comparison.line().startswith("FAIL: not compared: the reference is 402x874px")
    flat = compare(screen(size=(40, 40)), screen(size=(40, 40)), size=(40.0, 0.0)).comparison
    assert flat.shape == "a picture has no height"


def test_many_small_changes_list_the_largest_and_count_the_rest() -> None:
    changed = screen(size=(400, 400))
    draw = ImageDraw.Draw(changed)
    for n in range(BOXES_MAX + 3):
        x, y = 10 + (n % 6) * 60, 10 + (n // 6) * 60
        draw.rectangle((x, y, x + 10 + n, y + 10), fill="blue")
    comparison = compare(screen(size=(400, 400)), changed).comparison
    assert len(comparison.boxes) == BOXES_MAX and comparison.more_boxes == 3
    assert comparison.box_lines()[-1] == "  and 3 smaller areas"
    single = Comparison((1, 1), 1, 0, 6, False, 1, 0, (), 1)
    assert single.box_lines() == ["  and 1 smaller area"]


def test_specks_count_in_the_share_but_draw_no_box() -> None:
    changed = screen(size=(200, 200))
    ImageDraw.Draw(changed).rectangle((100, 100, 101, 101), fill="black")
    comparison = compare(screen(size=(200, 200)), changed, threshold_pct=0).comparison
    assert comparison.changed_pct > 0 and comparison.boxes == () and comparison.passed is False


def test_a_picture_smaller_than_a_cell_and_one_larger_than_the_working_size() -> None:
    tiny = compare(Image.new("RGB", (5, 5), "white"), Image.new("RGB", (5, 5), "black")).comparison
    assert tiny.changed_pct == 100 and [(box.w, box.h) for box in tiny.boxes] == [(5, 5)]
    big = compare(screen(size=(3200, 1600)), screen(size=(3200, 1600))).comparison
    assert big.passed is True and big.size == (3200, 1600)


def test_transparency_is_laid_on_white_and_anything_not_a_picture_is_refused() -> None:
    clear = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    assert decode(encoded(clear, "PNG")).getpixel((5, 5)) == (255, 255, 255)
    assert decode(encoded(Image.new("L", (4, 4), 9), "PNG")).getpixel((0, 0)) == (9, 9, 9)
    with pytest.raises(PictureUnreadable, match="could not be decoded"):
        decode(b"GIF89a not really")
    with pytest.raises(PictureUnreadable):
        compare(b"nothing", encoded(screen(), "PNG"))


def test_without_little_cms_colour_is_compared_in_ycbcr(monkeypatch: pytest.MonkeyPatch) -> None:
    from PIL import ImageCms

    def missing(*args: object) -> object:
        raise OSError("no Little CMS here")

    monkeypatch.setattr(ImageCms, "buildTransform", missing)
    assert to_lab(Image.new("RGB", (2, 2), "white")).mode == "YCbCr"
    comparison = compare(screen(), screen(mark=(10, 10, 60, 60), colour="blue")).comparison
    assert comparison.passed is False and comparison.boxes


def test_the_evidence_shows_both_pictures_and_the_heat_side_by_side() -> None:
    done = compare(encoded(screen(), "PNG"), encoded(screen(mark=(100, 300, 200, 330)), "PNG"), masks=[(0, 0, 402, 40)])
    with Image.open(BytesIO(done.picture())) as picture:
        assert picture.format == "PNG" and picture.width > 3 * 300 and picture.height > 700
    shape = compare(screen(), screen(size=(874, 402)))
    assert shape.picture().startswith(b"\x89PNG")


def test_a_host_compares_its_own_pictures_with_bounds_checked() -> None:
    report, picture = compare_images(encoded(screen(), "PNG"), encoded(screen(), "PNG"))
    assert report["passed"] is True and picture.startswith(b"\x89PNG")
    with pytest.raises(ValueError, match="tolerance is from"):
        compare_images(b"", b"", tolerance=0)
    with pytest.raises(ValueError, match="threshold_pct is from"):
        compare_images(b"", b"", threshold_pct=101)


def test_a_box_says_itself_rounded() -> None:
    assert Box(1.04, 2.06, 3.01, 4.0, 55.55).to_json() == {"x": 1.0, "y": 2.1, "w": 3.0, "h": 4.0, "changed_pct": 55.5}
