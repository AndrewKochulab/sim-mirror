# SPDX-License-Identifier: Apache-2.0
"""`sim_device state`: how the device is now, its baseline saved, each agent told once when the device no longer matches
it, and the device put back to it -- with what could not be put back said."""

from __future__ import annotations

import dataclasses
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.connectors.base import ConnectorError
from sim_mirror.core.actions import AgentActions
from sim_mirror.core.device_state import Baselines
from sim_mirror.platform.xcrun import XcrunResult
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import fixture_json, made, no_wait
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.testing.web import CannedWeb
from sim_mirror.tools.context import ToolContext
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result
from sim_mirror.web.page import ConsoleMessage, PageInfo

CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude · notes")
OTHER = Caller(scope("tp-1"), key="agent-2", title="Claude · other")
REGISTRY = ToolRegistry()


class Simulator:
    """What the fake simctl answers of the device's look, kept as it is set."""

    def __init__(self, rig: DeviceRig) -> None:
        self.ui = {"appearance": "light", "content_size": "large", "increase_contrast": "disabled"}
        self.status_bar = ""
        udid = made(1)
        rig.xcrun.on("simctl", "ui", udid, then=self.answer_ui)
        rig.xcrun.on("simctl", "status_bar", udid, then=self.answer_status_bar)
        rig.xcrun.on("simctl", "spawn", udid, "defaults", out="0\n")
        rig.xcrun.on(
            "simctl", "spawn", udid, "launchctl", "list",
            out="41\t0\tUIKitApplication:com.example.Notes[1][rb-legacy]\n",
        )  # fmt: skip
        rig.xcrun.on("simctl", "spawn", udid, "launchctl", "print", out="\truns = 1\n")

    def answer_ui(self, args: tuple[str, ...]) -> XcrunResult:
        if len(args) == 4:
            return XcrunResult(0, self.ui[args[3]] + "\n", "")
        self.ui[args[3]] = args[4]
        return XcrunResult(0, "", "")

    def answer_status_bar(self, args: tuple[str, ...]) -> XcrunResult:
        if args[3] == "list":
            return XcrunResult(0, f"Current Status Bar Overrides:\n===\n{self.status_bar}", "")
        self.status_bar = "" if args[3] == "clear" else "Time: 09:41\n"
        return XcrunResult(0, "", "")


def context(rig: DeviceRig, baselines: Baselines, caller: Caller = CALLER, **changes: Any) -> ToolContext:
    actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait)
    ctx = ToolContext(
        manager=rig.manager,
        actions=actions,
        caller=caller,
        config=rig.config.get(caller.scope),
        copy=rig.copy,
        sleep=no_wait,
        baselines=baselines,
    )
    return dataclasses.replace(ctx, **changes)


async def use(rig: DeviceRig, baselines: Baselines, arguments: dict[str, Any], **changes: Any) -> Result:
    return await REGISTRY.call("sim_device", arguments, context(rig, baselines, **changes))


def said(result: Result) -> str:
    return str(result["content"][0]["text"])


def lines(result: Result) -> dict[str, str]:
    return dict(line.split(": ", 1) for line in said(result).splitlines())


async def test_state_reads_the_device_and_its_baseline_is_saved_compared_and_put_back(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    baselines = Baselines(tmp_path / "run" / "baselines.json")
    await use(rig, baselines, {"action": "boot"})
    device = Simulator(rig)
    now = lines(await use(rig, baselines, {"action": "state", "bundle_id": "com.example.Notes"}))
    assert now == {
        "orientation": "portrait",
        "appearance": "light",
        "text_size": "large",
        "contrast": "off",
        "reduce_motion": "off",
        "status_bar": "the device's own",
        "location": "none set by SimMirror (one set elsewhere cannot be read)",
        "front_app": now["front_app"],
        "running": "com.example.Notes",
        "permissions": "none read",
        "input_path": "dtuhid reached this boot first or since: it takes dtuhid",
        "system_alert": "none",
        "baseline": "none saved (baseline: save keeps this state as it)",
    }
    assert now["front_app"] == "unknown (the device's tool cannot say)" or now["front_app"].startswith("none")

    saved = lines(await use(rig, baselines, {"action": "state", "baseline": "save"}))
    assert saved["baseline"].startswith(
        "saved (orientation, appearance, text_size, contrast, reduce_motion, status_bar"
    )
    assert (tmp_path / "run" / "baselines.json").stat().st_mode & 0o777 == 0o600
    assert lines(await use(rig, baselines, {"action": "state"}))["baseline"] == "matches the saved one"

    await use(rig, baselines, {"action": "appearance", "mode": "dark"})
    await use(rig, baselines, {"action": "status_bar", "preset": "demo"})
    await use(rig, baselines, {"action": "location", "latitude": 51.5, "longitude": -0.12})
    drifted = lines(await use(rig, baselines, {"action": "state"}))
    assert drifted["location"] == "set by SimMirror: located at 51.5, -0.12"
    assert drifted["baseline"].startswith(
        "differs -- appearance: was light, now dark; status_bar: was the device's own"
    )

    instance = rig.manager.instance(CALLER.scope)
    assert instance is not None
    actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait)
    note = await Baselines(tmp_path / "run" / "baselines.json").drift_note(rig.manager, actions, instance, OTHER)
    assert note is not None and note.startswith(f"{instance.name} differs from its saved baseline -- appearance")
    assert await baselines.drift_note(rig.manager, actions, instance, OTHER) is not None
    assert await baselines.drift_note(rig.manager, actions, instance, OTHER) is None, "told once"

    reset = await use(rig, baselines, {"action": "state", "baseline": "reset"})
    assert reset["isError"] is False
    put = lines(reset)
    assert put["baseline"].startswith("put back appearance light, status_bar the device's own, location none set")
    assert device.ui["appearance"] == "light" and device.status_bar == ""
    assert put["location"].startswith("none set by SimMirror")
    assert lines(await use(rig, baselines, {"action": "state"}))["baseline"] == "matches the saved one"
    assert lines(await use(rig, baselines, {"action": "state", "baseline": "reset"}))["baseline"] == (
        "put back nothing: it already matched"
    )
    await use(rig, baselines, {"action": "clear_location"})


async def test_a_baseline_that_cannot_be_set_again_is_said_and_the_answer_is_an_error(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    baselines = Baselines()
    await use(rig, baselines, {"action": "boot"})
    device = Simulator(rig)
    device.status_bar = "Time: 09:41\n"
    await use(rig, baselines, {"action": "state", "baseline": "save"})
    device.status_bar = ""
    reset = await use(rig, baselines, {"action": "state", "baseline": "reset"})
    assert reset["isError"] is True
    assert lines(reset)["not put back"] == (
        "status_bar: it was overridden: Time: 09:41, which SimMirror cannot set again: set it by hand"
    )


async def test_state_refuses_what_it_cannot_do(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    baselines = Baselines()
    await use(rig, baselines, {"action": "boot"})
    assert (
        said(await use(rig, baselines, {"action": "state", "baseline": "forget"})) == "baseline is one of save, reset"
    )
    assert said(await use(rig, baselines, {"action": "state", "bundle_id": ""})).startswith("bundle_id is an app's id")
    assert said(await use(rig, baselines, {"action": "state", "baseline": "reset"})).startswith(
        "this device has no baseline"
    )
    kept_nowhere = dataclasses.replace(context(rig, baselines), baselines=None)
    nowhere = await REGISTRY.call("sim_device", {"action": "state", "baseline": "save"}, kept_nowhere)
    assert said(nowhere).endswith("each agent is told when the device no longer matches it")
    instance = rig.manager.instance(CALLER.scope)
    assert instance is not None
    await use(rig, baselines, {"action": "state", "baseline": "save"})
    instance.busy = "building"
    busy = await use(rig, baselines, {"action": "state", "baseline": "reset"})
    assert said(busy) == "the device is busy: building" and busy["isError"] is True


async def test_state_names_an_alert_in_front_and_the_app_by_its_name(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    baselines = Baselines()
    await use(rig, baselines, {"action": "boot"})
    Simulator(rig)
    rig.idb.engine.document = fixture_json("ax-alert-upright-ios26.json")["native"]
    now = lines(await use(rig, baselines, {"action": "state"}))
    assert now["system_alert"].startswith("a system alert: Allow “Maps” to use your location? (buttons: Allow Once")
    assert now["front_app"] == "none: the home screen, or the system, is in front"


async def test_an_agent_is_told_nothing_when_the_device_has_no_baseline_or_matches_it(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    baselines = Baselines()
    await use(rig, baselines, {"action": "boot"})
    Simulator(rig)
    instance = rig.manager.instance(CALLER.scope)
    assert instance is not None
    actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait)
    assert await baselines.drift_note(rig.manager, actions, instance, OTHER) is None
    await use(rig, baselines, {"action": "state", "baseline": "save"})
    third = Caller(scope("tp-1"), key="agent-3", title="Claude · third")
    assert await baselines.drift_note(rig.manager, actions, instance, third) is None


async def test_a_screen_that_cannot_be_read_says_so_for_how_the_app_lies(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    baselines = Baselines()
    await use(rig, baselines, {"action": "boot"})
    Simulator(rig)
    rig.idb.engine.accessibility_errors.extend([ConnectorError("the reader stopped")] * 4)
    now = lines(await use(rig, baselines, {"action": "state"}))
    assert now["orientation"].startswith("portrait (as last read; ")
    assert now["system_alert"] == "unknown (the screen was not read)"


async def test_sim_act_with_a_timeline_says_each_steps_log_lines_and_refuses_a_wrong_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SIM_MIRROR_CRASH_REPORTS_DIR", str(tmp_path / "reports"))
    rig = DeviceRig(tmp_path)
    baselines = Baselines()
    await use(rig, baselines, {"action": "boot"})
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    rig.xcrun.on("simctl", "spawn", made(1), "log", "show", out=f"Timestamp\n{now} E Notes[1:2] it failed\n")
    ctx = context(rig, baselines)
    acted = await REGISTRY.call("sim_act", {"steps": [{"pause": 10}], "timeline": {"max_lines": 1}}, ctx)
    assert said(acted).splitlines()[2:] == [
        "timeline: the device's errors and faults (no app launched here: bundle_id names one), crash reports and web"
        " console, by step",
        "step 1: 1",
        f"  +0ms log: {now} E Notes[1:2] it failed",
    ]
    refused = await REGISTRY.call("sim_act", {"steps": [], "timeline": 3}, ctx)
    assert refused["isError"] is True and said(refused).startswith("no step was played: timeline is true")


async def test_sim_act_with_a_timeline_watches_the_page_in_front_and_says_what_it_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SIM_MIRROR_CRASH_REPORTS_DIR", str(tmp_path / "reports"))
    rig = DeviceRig(tmp_path)
    baselines = Baselines()
    await use(rig, baselines, {"action": "boot"})
    rig.xcrun.on("simctl", "spawn", made(1), "log", "show", out="Timestamp\n")
    web = CannedWeb([PageInfo("PID:34/1", "Shop", "com.example.shop", 34, "Cart", "about:blank", True)])
    web.messages = [ConsoleMessage("error", "boom", heard=time.time())]
    actions = AgentActions(rig.manager, rig.config, clock=rig.clock, sleep=no_wait, web=web)
    ctx = context(rig, baselines, actions=actions)
    acted = said(await REGISTRY.call("sim_act", {"steps": [{"pause": 10}], "timeline": True}, ctx))
    assert "step 1: 1" in acted and "console: error: boom" in acted, acted
