# SPDX-License-Identifier: Apache-2.0
"""``sim-mirror compare``: two picture files compared with no daemon and no device, as a CI job runs it -- exit 0
for a pass, 1 for a picture that differs, 2 for one that could not be compared."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from sim_mirror.cli.context import CliContext
from sim_mirror.cli.main import main


class Here:
    def __init__(self, root: Path) -> None:
        self.out, self.err = io.StringIO(), io.StringIO()
        self.ctx = CliContext(
            env={"SIM_MIRROR_STATE_DIR": str(root / "state")},
            cwd=root,
            stdout=self.out,
            stderr=self.err,
            stdin=io.StringIO(),
            home=root,
        )

    def __call__(self, *argv: str) -> int:
        return main(["compare", *argv], ctx=self.ctx)


def saved(path: Path, *, mark: bool = False, size: tuple[int, int] = (120, 240)) -> Path:
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 10, 100, 30), fill="black")
    if mark:
        draw.rectangle((20, 100, 80, 140), fill="red")
    image.save(path)
    return path


def test_a_picture_like_its_baseline_passes_and_one_that_differs_fails_with_where(tmp_path: Path) -> None:
    here = Here(tmp_path)
    saved(tmp_path / "base.png")
    saved(tmp_path / "same.png")
    assert here("base.png", "same.png") == 0
    assert here.out.getvalue().startswith("pass: 0% of pixels differ")
    saved(tmp_path / "changed.png", mark=True)
    here.out.truncate(0)
    assert here("base.png", str(tmp_path / "changed.png"), "--diff", "out/diff.png") == 1
    said = here.out.getvalue().replace("\x00", "")
    assert "FAIL" in said and "differs at x" in said and f"diff: {tmp_path / 'out' / 'diff.png'}" in said
    assert (tmp_path / "out" / "diff.png").read_bytes().startswith(b"\x89PNG")


def test_masks_scale_and_json(tmp_path: Path) -> None:
    here = Here(tmp_path)
    saved(tmp_path / "base.png", size=(240, 480))
    saved(tmp_path / "changed.png", mark=True, size=(240, 480))
    code = here("base.png", "changed.png", "--scale", "2", "--mask", "5,45,40,30", "--json", "--diff", "d.png")
    report = json.loads(here.out.getvalue())
    assert code == 0 and report["passed"] is True and report["size_pt"] == [120, 240] and report["masked_pct"] > 0
    assert report["diff"] == str(tmp_path / "d.png")
    here.out.truncate(0)
    here.out.seek(0)
    assert here("base.png", "changed.png", "--tolerance", "90", "--threshold", "50", "--json") == 0


def test_what_cannot_be_compared_exits_2(tmp_path: Path) -> None:
    here = Here(tmp_path)
    saved(tmp_path / "base.png")
    assert here("base.png", "missing.png") == 2 and "missing.png" in here.err.getvalue()
    (tmp_path / "text.png").write_text("not a picture")
    assert here("base.png", "text.png") == 2 and "could not be decoded" in here.err.getvalue()
    masks = [arg for n in range(9) for arg in ("--mask", f"{n},0,1,1")]
    assert here("base.png", "base.png", *masks) == 2 and "at most 8 masks" in here.err.getvalue()


def test_arguments_out_of_bounds_are_refused_by_the_parser(tmp_path: Path) -> None:
    here = Here(tmp_path)
    for bad in (["--mask", "1,2,3"], ["--mask", "0,0,0,5"], ["--scale", "9"], ["--tolerance", "x"]):
        with pytest.raises(SystemExit) as exited:
            here("a.png", "b.png", *bad)
        assert exited.value.code == 2
