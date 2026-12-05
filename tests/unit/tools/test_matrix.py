# SPDX-License-Identifier: Apache-2.0
"""`sim_matrix` on a rigged simulator: every cell's settings made through simctl, its steps played and its picture
taken, each picture compared with the base, every setting put back however the sweep ends, and the evidence kept."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import stat
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.connectors.base import Capability, ConnectorError
from sim_mirror.core.actions import ActionError, AgentActions
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.selections import Selections
from sim_mirror.platform.xcrun import XcrunResult
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import BOOTED_UDID, FULL_CONTROL, FakeConnector, fixture_json, made
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.tools import matrix
from sim_mirror.tools.context import ToolContext
from sim_mirror.tools.matrix import Cell, Outcome, plan, summary
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result, ToolRefused

REGISTRY = ToolRegistry()
CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude · notes")
TURNABLE = FULL_CONTROL | {Capability.ROTATE}


def upright() -> dict[str, Any]:
    frame = {"x": 0, "y": 0, "width": 402, "height": 874}
    button = {"type": "Button", "label": "Play", "frame": {"x": 20, "y": 100, "width": 80, "height": 40}}
    app = {"type": "Application", "label": "Probe", "frame": frame, "children": [button]}
    return {"elements": [app], "modal": None, "truncated": False, "orientation": "portrait"}


class Device:
    """A simulator whose settings simctl reads and writes, and whose screen is drawn from them."""

    def __init__(self, rig: DeviceRig, udid: str) -> None:
        self.settings = {"appearance": "light", "content_size": "large", "increase_contrast": "disabled"}
        self.set: list[tuple[str, str]] = []
        self.refuse: dict[str, str] = {}
        rig.xcrun.on("simctl", "ui", udid, then=self.ui)

    def ui(self, args: tuple[str, ...]) -> XcrunResult:
        option = args[3]
        if len(args) == 4:
            return XcrunResult(0, self.settings.get(option, "unsupported") + "\n", "")
        if option in self.refuse:
            return XcrunResult(1, "", self.refuse[option])
        self.settings[option] = args[4]
        self.set.append((option, args[4]))
        return XcrunResult(0, "", "")

    def screen(self, look: int) -> bytes:
        dark = self.settings["appearance"] == "dark"
        big = self.settings["content_size"] != "large"
        background = 20 if dark else 235
        boxes = [(10, 20, 100, 24 if big else 12, 255 - background), (10, 60, 120, 12, 128)]
        return picture(background=background, boxes=boxes)


class Rigged:
    def __init__(self, rig: DeviceRig, device: Device, engine: PictureEngine) -> None:
        self.rig, self.device, self.engine = rig, device, engine

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.advance(seconds)
        await asyncio.sleep(0)


async def rigged(tmp_path: Path, *, capabilities: frozenset[Capability] = TURNABLE) -> Rigged:
    holder: dict[str, Device] = {}
    engine = PictureEngine(lambda look: holder["device"].screen(look), document=upright())
    engine.turned = {
        "landscape_right": fixture_json("ax-probe-rotated-left-ios26.json"),
        "portrait": upright(),
    }
    native = FakeConnector("native", engine=engine, capabilities=capabilities)
    rig = DeviceRig(tmp_path, native=native)
    rig.config.set(recording_folder=str(tmp_path / "Movies"))
    device = holder["device"] = Device(rig, made(1))
    Device(rig, BOOTED_UDID).settings = device.settings
    await rig.up()
    return Rigged(rig, device, engine)


def context(r: Rigged, **changes: Any) -> ToolContext:
    ctx = ToolContext(
        manager=r.rig.manager,
        actions=AgentActions(r.rig.manager, r.rig.config, clock=r.rig.clock, sleep=r.sleep),
        caller=CALLER,
        config=r.rig.config.get(CALLER.scope),
        copy=r.rig.copy,
        sleep=r.sleep,
        clock=r.rig.clock,
    )
    return dataclasses.replace(ctx, **changes)


async def use(r: Rigged, arguments: dict[str, Any], **changes: Any) -> Result:
    return await REGISTRY.call("sim_matrix", arguments, context(r, **changes))


def said(result: Result) -> str:
    return str(result["content"][0]["text"])


async def test_two_orientations_text_sizes_and_appearances_are_swept_and_put_back(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    result = await use(
        r,
        {
            "orientation": ["portrait", "landscape_right"],
            "text_size": ["large", "accessibility-large"],
            "appearance": ["light", "dark"],
            "steps": [{"tap": [60, 120]}],
            "label": "Home screen",
            "return_image": True,
        },
    )
    report = result["structuredContent"]
    assert result["isError"] is False, said(result)
    cells = report["cells"]
    assert [cell["name"] for cell in cells[:2]] == ["portrait, large, light", "portrait, large, dark"]
    assert cells[4]["settings"] == {"orientation": "landscape_right", "text_size": "large", "appearance": "light"}
    assert all(cell["steps"] == "ok" and cell["digest"] for cell in cells)
    assert cells[0]["diff_pct"] == 0 and cells[1]["diff_pct"] > 50 and cells[1]["diff_with"] == 1
    assert cells[4]["size_pt"] == [874, 402] and cells[4]["diff_with"] is None and cells[5]["diff_with"] == 5
    assert cells[4]["diff_note"] == "no cell of its shape before it"
    assert r.engine.turns == ["portrait", "landscape_right", "portrait"]
    assert r.device.settings == {"appearance": "light", "content_size": "large", "increase_contrast": "disabled"}
    assert report["restored"] == [
        "appearance put back to light",
        "text_size put back to large",
        "orientation put back to portrait",
    ]
    folder = Path(report["evidence"]["folder"])
    assert folder.parent == tmp_path / "Movies" / "matrix" and folder.name.endswith("-home-screen.matrix")
    assert sorted(path.name for path in folder.iterdir())[:2] == [
        "cell-01-portrait-large-light.jpg",
        "cell-02-portrait-large-dark.jpg",
    ]
    assert stat.S_IMODE(Path(cells[0]["screenshot"]).stat().st_mode) == 0o600
    assert json.loads(Path(report["evidence"]["report"]).read_text())["cells"][7]["cell"] == 8
    assert result["content"][1]["mimeType"] == "image/png"
    text = said(result)
    assert text.startswith("swept 8 of 8 cells in ") and " 2. portrait, large, dark: ok · #" in text
    assert "% differs from 1" in text and "restored: appearance put back to light" in text


async def test_a_setting_the_device_refuses_ends_the_sweep_and_the_rest_is_put_back(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    r.device.refuse["increase_contrast"] = "contrast is broken today"
    result = await use(r, {"appearance": ["dark"], "contrast": [False, True]})
    report = result["structuredContent"]
    assert result["isError"] is True and report["passed"] is False
    assert report["ended"].startswith("the device refused contrast contrast off: ")
    assert report["cells"][0]["skipped"].startswith("contrast could not be set") and report["cells"][1]["skipped"]
    assert report["restored"] == ["appearance put back to light"] and r.device.settings["appearance"] == "light"
    assert "ended early: the device refused contrast" in said(result)


async def test_reduce_motion_on_a_simulator_ends_the_sweep_saying_why(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    result = await use(r, {"reduce_motion": [True]})
    assert result["isError"] is True and "simctl has no way to" in result["structuredContent"]["ended"]
    assert result["structuredContent"]["restored"] == []


async def test_a_setting_unchanged_or_unread_is_said_and_one_that_cannot_be_put_back_fails(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    r.device.settings["increase_contrast"] = "unknown"
    result = await use(r, {"contrast": [True], "text_size": ["large"]})
    restored = result["structuredContent"]["restored"]
    assert restored == [
        "could not put back contrast: the device did not say what it was; left at contrast on",
        "text_size large as it was",
    ]
    assert result["isError"] is True
    r.device.settings["increase_contrast"] = "disabled"

    async def unturnable(*args: Any, **kwargs: Any) -> Any:
        raise ActionError("the helper went away")

    calls = {"n": 0}
    real = r.rig.manager.changes

    def failing_changes(instance: DeviceInstance) -> Any:
        changes = real(instance)
        calls["n"] += 1
        return changes

    r.rig.manager.changes = failing_changes  # type: ignore[method-assign]
    stays = await use(r, {"orientation": ["portrait"]})
    assert stays["structuredContent"]["restored"] == ["orientation portrait as it was"]
    r.device.refuse["appearance"] = "no"
    r.device.settings["appearance"] = "light"
    bad = await use(r, {"appearance": ["light"], "orientation": ["landscape_right"]})
    assert bad["structuredContent"]["restored"] == ["orientation put back to portrait"]
    actions = AgentActions(r.rig.manager, r.rig.config, clock=r.rig.clock, sleep=r.sleep)
    turns = {"n": 0}
    rotate = actions.rotate

    async def once(*args: Any, **kwargs: Any) -> Any:
        turns["n"] += 1
        if turns["n"] > 1:
            raise ActionError("the helper went away")
        return await rotate(*args, **kwargs)

    actions.rotate = once  # type: ignore[method-assign]
    unturned = await use(r, {"orientation": ["landscape_right"]}, actions=actions)
    assert unturned["structuredContent"]["restored"] == [
        "could not put back orientation portrait: the helper went away"
    ]
    assert unturned["isError"] is True
    del r.device.refuse["appearance"]
    r.device.settings["appearance"] = "light"
    r.device.refuse["content_size"] = "no"
    first = {"n": 0}
    ui = r.device.ui

    def size_once(args: tuple[str, ...]) -> XcrunResult:
        if len(args) == 5 and args[3] == "content_size":
            first["n"] += 1
            if first["n"] == 1:
                r.device.settings["content_size"] = args[4]
                return XcrunResult(0, "", "")
        return ui(args)

    r.device.ui = size_once  # type: ignore[method-assign]
    r.rig.xcrun.on("simctl", "ui", made(1), then=size_once)
    kept = await use(r, {"text_size": ["small"]})
    assert kept["structuredContent"]["restored"][0].startswith("could not put back text_size large: ")


async def test_a_failed_step_marks_its_cell_and_the_sweep_goes_on(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    result = await use(r, {"appearance": ["light", "dark"], "steps": [{"tap": "e99"}]})
    cells = result["structuredContent"]["cells"]
    assert result["isError"] is True and all(cell["failed"] for cell in cells)
    assert cells[0]["steps"].startswith(("failed", "error", "a step failed"))
    assert cells[1]["screenshot"] and "FAILED " in said(result)


async def test_a_cell_whose_screen_cannot_be_read_has_no_picture(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    r.engine.screenshot_errors = [ConnectorError("the screen went dark")] * 3
    result = await use(r, {"appearance": ["light", "dark"], "base": 1})
    cells = result["structuredContent"]["cells"]
    assert cells[0]["failed"] is True and cells[0]["steps"].startswith("failed: ") and cells[0]["screenshot"] is None
    assert cells[1]["diff_note"] == "cell 1, the base, has no picture"
    assert "1. light: FAILED" in said(result) and "no picture" in said(result)


async def test_out_of_time_cells_are_skipped(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    result = await use(r, {"appearance": ["light", "dark"], "max_s": 30, "steps": [{"pause": 20000}, {"pause": 11000}]})
    cells = result["structuredContent"]["cells"]
    assert cells[1]["skipped"] == "out of time: max_s is 30" and result["isError"] is True
    assert "2. dark: skipped: out of time" in said(result)


async def test_relaunch_and_cell_checks_run_in_every_cell(tmp_path: Path) -> None:
    r = await rigged(tmp_path)

    class Counts:
        name = "count"

        def __init__(self) -> None:
            self.n = 0

        async def check(self, ctx: ToolContext, instance: DeviceInstance) -> dict[str, Any]:
            self.n += 1
            if self.n == 2:
                raise ActionError("could not look")
            return {"n": self.n}

    counts = Counts()
    run = matrix.make_run([counts])
    result = await run({"appearance": ["light", "dark", "light"][:2], "relaunch": "com.example.app"}, context(r))
    cells = result["structuredContent"]["cells"]
    assert cells[0]["checks"] == {"count": {"n": 1}} and cells[1]["checks"] == {"count": {"error": "could not look"}}
    launches = [args for args in r.rig.argv() if args[:2] == ("simctl", "launch")]
    assert len(launches) == 2 and "com.example.app" in launches[0]
    assert '    count: {"n": 1}' in said(result)


async def test_several_devices_each_run_every_combination(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    result = await use(r, {"devices": [made(1), BOOTED_UDID], "appearance": ["dark"]})
    assert result["isError"] is False, said(result)
    report = result["structuredContent"]
    assert [cell["device"] for cell in report["cells"]] == [made(1), BOOTED_UDID]
    assert report["cells"][0]["name"].endswith(", dark") and report["cells"][0]["name"] != "dark"
    assert all(line.split(": ", 1)[1] == "appearance put back to light" for line in report["restored"])
    only = await use(r, {"devices": [made(1)]})
    assert only["structuredContent"]["cells"][0]["settings"] == {}


async def test_a_device_another_agent_works_on_is_refused(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    selections = Selections(clock=r.rig.clock)
    other = Caller(scope("tp-1"), key="agent-2", title="Codex #bbbb")
    selections.begin(other)
    selections.bind(other, BOOTED_UDID)
    result = await use(r, {"devices": [BOOTED_UDID], "appearance": ["dark"]}, selections=selections, per_agent=True)
    assert result["isError"] is True and "is worked on by another agent (Codex #bbbb)" in said(result)


async def test_what_the_device_cannot_do_is_refused_before_anything_changes(tmp_path: Path) -> None:
    r = await rigged(tmp_path, capabilities=FULL_CONTROL)
    result = await use(r, {"orientation": ["portrait"]})
    assert result["isError"] is True and "sim_matrix's orientation needs rotate" in said(result)
    assert r.device.set == []


async def test_settings_that_cannot_be_read_refuse_the_sweep(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    r.rig.xcrun.on("simctl", "ui", made(1), "appearance", rc=1, err="simctl is unwell")
    result = await use(r, {"appearance": ["dark"]})
    assert result["isError"] is True and "nothing was changed: the device's settings could not be read" in said(result)


async def test_an_error_in_the_middle_still_puts_everything_back(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    actions = AgentActions(r.rig.manager, r.rig.config, clock=r.rig.clock, sleep=r.sleep)

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("something unexpected")

    actions.wait = broken  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        await use(r, {"appearance": ["dark"]}, actions=actions)
    assert r.device.settings["appearance"] == "light"


async def test_evidence_that_cannot_be_kept_is_said_and_old_sweeps_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = await rigged(tmp_path)
    r.rig.config.set(recording_keep=1)
    first = await use(r, {"appearance": ["dark"], "label": "a"})
    second = await use(r, {"appearance": ["dark"], "label": "a"})
    assert not Path(first["structuredContent"]["evidence"]["folder"]).exists()
    assert "-a" in Path(second["structuredContent"]["evidence"]["folder"]).name

    def full(path: Path, data: bytes, *, mode: int | None = None) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(matrix, "write_atomic", full)
    kept = await use(r, {"appearance": ["dark"]})
    assert kept["structuredContent"]["evidence"] is None and "the evidence could not be kept" in said(kept)


async def test_a_real_iphone_is_not_turned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    r = await rigged(tmp_path)
    instance = await r.rig.up()
    monkeypatch.setattr(instance, "kind", "physical")
    with pytest.raises(ToolRefused, match="turned in the hand"):
        matrix._require(
            context(r),
            instance,
            matrix._sweep({"orientation": ["portrait"]}, context(r)),
            plan({"orientation": ["portrait"]}),
        )


@pytest.mark.parametrize(
    ("arguments", "refusal"),
    [
        ({}, "name at least one axis to sweep"),
        ({"orientation": ["sideways"]}, "orientation lists 1 to 6 different values of"),
        ({"appearance": ["dark", "dark"]}, "appearance lists 1 to 6 different values"),
        ({"contrast": [1]}, "contrast lists 1 to 6 different values of: false, true"),
        ({"text_size": "large"}, "text_size lists"),
        ({"devices": "x"}, "devices lists 1 to 4 different device UDIDs"),
        ({"devices": ["a", "a"]}, "devices lists"),
        (
            {
                "text_size": ["extra-small", "small", "medium", "large", "extra-large", "extra-extra-large"],
                "appearance": ["light", "dark"],
                "orientation": ["portrait", "landscape_left", "landscape_right"],
            },
            "that is 36 cells; a sweep runs at most 32",
        ),
        ({"appearance": ["dark"], "base": 2}, "base must be"),
        ({"appearance": ["dark"], "label": "!!"}, "label needs a letter or a digit"),
        ({"appearance": ["dark"], "relaunch": "not a bundle"}, "relaunch is the bundle id"),
        ({"appearance": ["dark"], "wait": {"nope": 1}}, "nothing was played: the wait is refused"),
        ({"appearance": ["dark"], "width": 10}, "width must be"),
    ],
)
async def test_what_is_refused(tmp_path: Path, arguments: dict[str, Any], refusal: str) -> None:
    r = await rigged(tmp_path)
    result = await use(r, arguments)
    assert result["isError"] is True and refusal in said(result), said(result)
    assert r.device.set == []


def test_a_cell_is_named_by_its_settings() -> None:
    cell = Cell(1, None, {"contrast": True, "reduce_motion": False})
    assert cell.name() == "contrast on, reduce motion off" and Cell(1, None, {}).name() == "as it is"
    assert plan({"devices": ["a", "b"], "appearance": ["dark"]})[1] == Cell(2, "b", {"appearance": "dark"})
    outcome = Outcome(cell, "SM iPhone")
    assert outcome.name == "contrast on, reduce motion off"


def test_a_summary_without_evidence_says_so() -> None:
    report = {
        "cells": [],
        "duration_s": 1.0,
        "base": 1,
        "ended": None,
        "restored": [],
        "evidence": None,
        "evidence_error": "disk full",
    }
    assert summary(report)[-1] == "note: the evidence could not be kept: disk full"
    assert summary({**report, "evidence_error": None})[-1].startswith("swept 0 of 0")


async def test_audit_runs_sim_audit_in_every_cell_and_counts_without_failing_a_cell(tmp_path: Path) -> None:
    r = await rigged(tmp_path)
    # The probe's Play button is 40 points tall: under the 44 a control should be.
    result = await use(r, {"appearance": ["light", "dark"], "audit": True})
    assert not result.get("isError")
    cells = result["structuredContent"]["cells"]
    audit = cells[0]["checks"]["audit"]
    assert audit["line"] == "1 findings: 0 errors, 1 warnings, 0 info (min_target 44)"
    assert audit["kinds"] == {"small_target": 1} and audit["warning"] + audit["error"] + audit["info"] == 1
    assert audit["listed"][0].startswith("#1 ") and "small_target" in audit["listed"][0]
    assert any(note.startswith("web checks not run") for note in audit["notes"])
    lines = said(result).splitlines()
    assert any(line.startswith("    audit: 1 findings") for line in lines)
    assert any(line.startswith("      #1 ") for line in lines)
    sheet_note = matrix._audited(Outcome(Cell(1, None, {}), checks={"audit": audit}))
    assert sheet_note == " · 1 finding"
    clean = {**audit, "error": 0, "warning": 0, "info": 0}
    assert matrix._audited(Outcome(Cell(1, None, {}), checks={"audit": clean})) == " · no findings"
    assert matrix._audited(Outcome(Cell(1, None, {}), checks={"audit": {"error": "x"}})) == ""
    # Without audit, no cell is audited.
    plain = await use(r, {"appearance": ["light"]})
    assert plain["structuredContent"]["cells"][0]["checks"] == {}
