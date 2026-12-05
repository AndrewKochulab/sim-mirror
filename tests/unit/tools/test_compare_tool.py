# SPDX-License-Identifier: Apache-2.0
"""`sim_compare` on a rigged device whose screenshots are made-up pictures: a baseline saved, the screen compared with
it -- passing, then failing with a box once the screen changes -- masks, regions, saved images, and every refusal."""

from __future__ import annotations

import dataclasses
import json
import stat
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.core.actions import AgentActions
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FakeConnector, no_wait
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.tools import compare as tool
from sim_mirror.tools.context import ToolContext
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result

REGISTRY = ToolRegistry()
CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude · notes")
PLAIN = picture(boxes=[(10, 20, 100, 12, 40), (10, 60, 120, 12, 80)])
#: The same screen with a dark box where a label grew: 60 to 100 pixels across, 200 to 230 down, of 160x348.
CHANGED = picture(boxes=[(10, 20, 100, 12, 40), (10, 60, 120, 12, 80), (60, 200, 40, 30, 0)])


class Screen:
    """What the rigged device shows now."""

    def __init__(self) -> None:
        self.now = PLAIN

    def __call__(self, look: int) -> bytes:
        return self.now


async def rigged(tmp_path: Path) -> tuple[DeviceRig, Screen]:
    shown = Screen()
    rig = DeviceRig(tmp_path, idb=FakeConnector("idb", engine=PictureEngine(shown)))
    rig.config.set(recording_folder=str(tmp_path / "Movies"))
    await rig.up()
    return rig, shown


async def use(rig: DeviceRig, arguments: dict[str, Any], **changes: Any) -> Result:
    ctx = ToolContext(
        manager=rig.manager,
        actions=AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait),
        caller=CALLER,
        config=rig.config.get(CALLER.scope),
        copy=rig.copy,
        sleep=no_wait,
        folder=rig.root / "project",
    )
    return await REGISTRY.call("sim_compare", arguments, dataclasses.replace(ctx, **changes))


def said(result: Result) -> str:
    return str(result["content"][0]["text"])


async def test_a_baseline_is_saved_then_passes_and_a_change_fails_with_a_box(tmp_path: Path) -> None:
    rig, shown = await rigged(tmp_path)
    (tmp_path / "project").mkdir()
    saved = await use(rig, {"reference": "baselines/home", "save_baseline": True})
    baseline = tmp_path / "project" / "baselines" / "home.png"
    assert saved["isError"] is False and said(saved).startswith(f"saved the baseline {baseline}")
    assert baseline.read_bytes().startswith(b"\x89PNG") and stat.S_IMODE(baseline.stat().st_mode) == 0o600
    assert saved["structuredContent"]["size_pt"] == [402, 874]
    again = await use(rig, {"reference": "baselines/home.png", "save_baseline": True})
    assert again["isError"] is True and "is there already: give overwrite: true" in said(again)
    assert (await use(rig, {"reference": "baselines/home.png", "save_baseline": True, "overwrite": True}))[
        "isError"
    ] is False

    same = await use(rig, {"reference": "baselines/home.png", "label": "Home"})
    report = same["structuredContent"]
    assert same["isError"] is False and report["passed"] is True and report["compared"] == "the screen"
    assert said(same).splitlines()[1].startswith("pass: 0% of pixels differ")
    diff = Path(report["evidence"]["diff"])
    assert diff.parent == tmp_path / "Movies" / "compare" and "-home.compare.png" in diff.name
    assert json.loads(Path(report["evidence"]["report"]).read_text())["passed"] is True

    shown.now = CHANGED
    changed = await use(rig, {"reference": "baselines/home.png", "return_image": True, "label": "Home"})
    report = changed["structuredContent"]
    assert changed["isError"] is True and report["passed"] is False
    box = report["boxes"][0]
    assert box["x"] == pytest.approx(60 * 402 / 160, abs=6) and box["y"] == pytest.approx(200 * 874 / 348, abs=6)
    assert "differs at x" in said(changed) and changed["content"][1]["mimeType"] == "image/png"
    assert report["evidence"]["diff"] != str(diff)

    masked = await use(
        rig, {"reference": "baselines/home.png", "mask": [{"x": 130, "y": 480, "w": 140, "h": 120}], "tolerance": 8}
    )
    assert masked["isError"] is False and masked["structuredContent"]["masked_pct"] > 0


async def test_a_region_and_a_ref_mask_are_in_the_screen_s_points(tmp_path: Path) -> None:
    rig, _shown = await rigged(tmp_path)
    region = {"x": 100, "y": 400, "w": 200, "h": 200}
    kept = str(tmp_path / "Movies" / "r.jpg")
    assert (await use(rig, {"reference": kept, "region": region, "save_baseline": True}))["isError"] is False
    assert (tmp_path / "Movies" / "r.jpg").read_bytes().startswith(b"\xff\xd8")
    result = await use(rig, {"reference": kept, "region": region, "mask": ["e1"], "threshold_pct": 50})
    assert result["structuredContent"]["compared"] == "the region at x 100 y 400 w 200 h 200 pt", said(result)


async def test_a_saved_image_is_compared_without_the_device(tmp_path: Path) -> None:
    rig, _shown = await rigged(tmp_path)
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "design.png").write_bytes(PLAIN)
    (folder / "shot.jpg").write_bytes(CHANGED)
    result = await use(rig, {"reference": "design.png", "image": "shot.jpg", "scale": 2})
    report = result["structuredContent"]
    assert (
        result["isError"] is True and report["size_pt"] == [80, 174] and report["compared"] == str(folder / "shot.jpg")
    )
    masked = await use(
        rig,
        {"reference": "design.png", "image": "shot.jpg", "mask": [{"x": 28, "y": 98, "w": 24, "h": 20}], "scale": 2},
    )
    assert masked["isError"] is False, said(masked)


@pytest.mark.parametrize(
    ("arguments", "refusal"),
    [
        ({}, "reference names the picture to compare with"),
        ({"reference": "missing.png"}, "there is no reference at"),
        ({"reference": "/etc/hosts.png"}, "reference must be inside"),
        ({"reference": "a.gif"}, "reference ends in .jpg, .jpeg, .png -- a picture is a JPEG or a PNG"),
        ({"reference": "a.png", "tolerance": 0}, "tolerance is a number from 0.5 to 100"),
        ({"reference": "a.png", "threshold_pct": True}, "threshold_pct is a number from 0 to 100"),
        ({"reference": "a.png", "mask": "e1"}, "mask lists at most 8 regions"),
        ({"reference": "a.png", "label": "!!"}, "label needs a letter or a digit"),
        ({"reference": "a.png", "image": "b.png", "save_baseline": True}, "leave image out"),
        ({"reference": "a.png", "overwrite": True}, "overwrite goes with save_baseline: true"),
        ({"reference": "new.png", "save_baseline": True, "mask": []}, "mask is for comparing"),
        ({"reference": "a.png", "scale": 2}, "scale is for a saved image"),
        ({"reference": "a.png", "image": "a.png", "region": "e1"}, "a saved image is compared whole"),
        ({"reference": "a.png", "image": "a.png", "mask": ["e1"]}, "a mask on a saved image is a rectangle"),
        ({"reference": "a.png", "image": "a.png", "mask": [{"x": 0, "y": 0, "w": 0, "h": 1}]}, "is a rectangle"),
        ({"reference": "a.png", "image": "missing.png"}, "there is no image at"),
        ({"reference": "text.png"}, "could not be decoded"),
    ],
)
async def test_what_is_refused(tmp_path: Path, arguments: dict[str, Any], refusal: str) -> None:
    rig, _shown = await rigged(tmp_path)
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "a.png").write_bytes(PLAIN)
    (folder / "text.png").write_text("not a picture")
    result = await use(rig, arguments)
    assert result["isError"] is True and refusal in said(result), said(result)


async def test_a_file_too_large_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rig, _shown = await rigged(tmp_path)
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "a.png").write_bytes(PLAIN)
    monkeypatch.setattr(tool, "FILE_MAX", 10)
    result = await use(rig, {"reference": "a.png"})
    assert "is larger than 0 MB" in said(result)


async def test_evidence_that_cannot_be_kept_is_said_and_old_evidence_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig, _shown = await rigged(tmp_path)
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "a.png").write_bytes(PLAIN)
    rig.config.set(recording_keep=1)
    first = await use(rig, {"reference": "a.png", "label": "one"})
    second = await use(rig, {"reference": "a.png", "label": "one"})
    assert not Path(first["structuredContent"]["evidence"]["diff"]).exists()
    assert Path(second["structuredContent"]["evidence"]["report"]).exists()

    def full(path: Path, data: bytes, *, mode: int | None = None) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(tool, "write_atomic", full)
    kept = await use(rig, {"reference": "a.png"})
    assert kept["structuredContent"]["evidence"] is None and "the evidence could not be kept" in said(kept)
