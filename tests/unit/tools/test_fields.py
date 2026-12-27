# SPDX-License-Identifier: Apache-2.0
"""Answers in fields: every tool's, once for a call that worked and once for one that was refused, with its code -- the
text beside them the same as without, and nothing new for a client that did not ask."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import re
from pathlib import Path
from typing import Any

from sim_mirror.build.runner import BuildRefused
from sim_mirror.build.source import Source
from sim_mirror.build.xcodebuild import BuildRunner
from sim_mirror.config.model import SimConfig
from sim_mirror.connectors.base import ConnectorError
from sim_mirror.core.actions import ActionError, AgentActions
from sim_mirror.core.codes import CODES, code_of
from sim_mirror.core.device_state import Baselines
from sim_mirror.core.recordings import Recordings
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import FakeConnector, FakeEngine, FakeProcess, fixture, fixture_json, made
from sim_mirror.testing.pictures import PictureEngine, picture
from sim_mirror.testing.recording import FakeRenderer, SimctlRecorder
from sim_mirror.testing.rig import VIEW_ONLY, DeviceRig, scope
from sim_mirror.testing.web import CannedWeb
from sim_mirror.tools.answers import build_fields
from sim_mirror.tools.context import ToolContext
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result, ToolRefused
from sim_mirror.web.page import PageInfo

CALLER = Caller(scope("tp-1"), key="agent-1", title="Claude · notes")
REGISTRY = ToolRegistry()
BUNDLE = "com.example.probe.notes"
CART = PageInfo("PID:34/1", "Shop", "com.example.shop", 34, "Cart", "about:blank", True)


class Bench:
    """One device with everything a tool can use beside it: a renderer for recordings, a build runner, a web page."""

    def __init__(self, tmp_path: Path, engine: FakeEngine | None = None, **devices: Any) -> None:
        shown = engine or PictureEngine(lambda look: picture(boxes=[(10, 20, 100, 12, 40)]))
        devices.setdefault("idb", FakeConnector("idb", engine=shown))
        self.rig = DeviceRig(tmp_path, **devices)
        self.rig.config.set(recording_folder=str(tmp_path / "Movies"))
        self.engine = shown
        self.folder = tmp_path / "NotesProbe"
        (self.folder / "NotesProbe.xcodeproj").mkdir(parents=True)
        (
            self.rig.xcrun.on("xcodebuild", "-list", out=fixture("xcodebuild-list.json"))
            .on("xcodebuild", "-showBuildSettings", out=fixture("xcodebuild-settings.json"))
            .on("xcresulttool", "get", "build-results", out=fixture("xcresult-build-ok.json"))
            .on("xcresulttool", "get", "test-results", "summary", out=fixture("xcresult-test-summary.json"))
            .on("xcresulttool", "get", "test-results", "tests", out=fixture("xcresult-test-tests.json"))
            .on("simctl", "launch", out=f"{BUNDLE}: 81234\n")
        )
        self.process = FakeProcess(5000)
        self.process.finish(0)
        self.builds = BuildRunner(self.rig.state, xcrun=self.rig.xcrun, start=self.start, source=self.source)
        self.recordings = Recordings(
            FakeRenderer(sizes={"mp4": 2_500_000, "gif": 40_000}, duration_s=6.2),
            tool_recorder=SimctlRecorder(),
            folder_for=lambda config: tmp_path / "Movies",
        )
        self.actions = AgentActions(
            self.rig.manager, self.rig.config, clock=self.rig.clock, sleep=self.sleep, web=CannedWeb([CART])
        )

    async def sleep(self, seconds: float) -> None:
        self.rig.clock.advance(seconds)
        await asyncio.sleep(0)

    async def start(self, *args: str, log_path: Path, developer_dir: str = "", cwd: Path | None = None) -> FakeProcess:
        return self.process

    async def source(self, folder: Path) -> Source | str:
        return ""

    async def use(self, name: object, arguments: object, *, fields: bool = True, **changes: Any) -> Result:
        config: SimConfig = dataclasses.replace(self.rig.config.get(CALLER.scope), build_tools=True)
        ctx = ToolContext(
            manager=self.rig.manager,
            actions=self.actions,
            caller=CALLER,
            config=config,
            copy=self.rig.copy,
            sleep=self.sleep,
            clock=self.rig.clock,
            builds=self.builds,
            folder=self.folder,
            shells_allowed=True,
            recordings=self.recordings,
            fields=fields,
        )
        return await REGISTRY.call(name, arguments, dataclasses.replace(ctx, **changes))

    async def ask(self, name: object, arguments: object, **changes: Any) -> dict[str, Any]:
        found = (await self.use(name, arguments, **changes))["structuredContent"]
        assert isinstance(found, dict)
        return found

    async def refused(self, name: object, arguments: object, **changes: Any) -> str:
        """The code of a call that was refused -- whose message is the text's own."""
        result = await self.use(name, arguments, **changes)
        found = result["structuredContent"]["refused"]
        assert result["isError"] is True and found["message"] == said(result) and found["code"] in CODES
        return str(found["code"])


def said(result: Result) -> str:
    return str(result["content"][0]["text"])


# -- every tool, once good and once refused --------------------------------------------------------------------------


async def test_a_devices_answers_name_it_and_say_what_it_can_do(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    assert (await bench.ask("sim_device", {}))["device"] is None, "info starts nothing"
    booted = (await bench.ask("sim_device", {"action": "boot"}))["device"]
    assert booted["udid"] == made(1) and booted["state"] == "ready" and booted["kind"] == "simulator"
    assert (booted["width_pt"], booted["height_pt"], booted["orientation"]) == (402, 874, "portrait")
    assert "input_touch" in booted["can"] and booted["busy"] is None
    listed = (await bench.ask("sim_device", {"action": "list"}))["devices"]
    mine = next(device for device in listed if device["udid"] == made(1))
    assert mine["in_use"] and mine["default"] and mine["usable"] and mine["may_choose"] and mine["used_by"] == []
    assert "agents" not in mine
    assert (await bench.ask("sim_device", {"action": "info"}))["device"]["udid"] == made(1)
    other = next(device["udid"] for device in listed if device["udid"] != made(1))
    assert (await bench.ask("sim_device", {"action": "choose", "udid": made(1)}))["switched"] is False
    moved = await bench.ask("sim_device", {"action": "choose", "udid": other})
    assert moved["switched"] is True and moved["device"]["udid"] == other
    health = await bench.ask("sim_device", {"action": "health"})
    assert health["ready"] is True and health["screen"]["ok"] and health["reading"]["ok"] and health["touch"]["ok"]
    dark = await bench.ask("sim_device", {"action": "appearance", "mode": "dark"})
    assert dark["changed"] == "appearance" and dark["did"] and dark["also"] is None
    state = await bench.ask("sim_device", {"action": "state"})
    assert state["state"]["orientation"] == "portrait" and state["baseline"] is None and state["drift"] is None
    again = await bench.ask("sim_device", {"action": "restart"})
    assert again["restarted"] is True and again["device"]["state"] == "ready"
    ended = await bench.ask("sim_device", {"action": "stop", "shutdown": True})
    assert ended == {"stopped": True, "udid": other, "shut_down": True}
    assert (await bench.ask("sim_device", {"action": "stop"}))["stopped"] is False
    assert await bench.refused("sim_device", {"action": "fly"}) == "bad_arguments"
    assert await bench.refused("sim_device", {"action": "rotate", "to": "portrait"}) == "unsupported"
    assert await bench.refused("sim_device", {"action": "state", "baseline": "reset"}) == "not_found"
    instance = bench.rig.manager.instance(CALLER.scope)
    assert instance is not None
    instance.busy = "building"
    assert await bench.refused("sim_device", {"action": "restart"}) == "busy"


async def test_a_baselines_saving_and_resetting_say_what_was_put_back(tmp_path: Path) -> None:
    bench, kept = Bench(tmp_path), Baselines()
    saved = await bench.ask("sim_device", {"action": "state", "baseline": "save"}, baselines=kept)
    assert saved["saved"] is True and saved["baseline"] and saved["drift"] == []
    back = await bench.ask("sim_device", {"action": "state", "baseline": "reset"}, baselines=kept)
    assert back["put_back"] == [] and back["not_put_back"] == []


async def test_a_screen_is_given_whole_with_each_elements_kind_name_frame_and_state(tmp_path: Path) -> None:
    document = copy.deepcopy(fixture_json("ax-settings-interactable.json"))
    long = "Recently deleted groceries and everything else that would never fit on one short line of a snapshot"
    document["elements"][0]["children"][0]["label"] = long
    bench = Bench(tmp_path, FakeEngine(document=document))
    first = await bench.ask("sim_snapshot", {})
    screen = first["screen"]
    assert first["changed"] is True and first["device"]["udid"] == made(1)
    assert (screen["app"], screen["width_pt"], screen["height_pt"]) == ("Settings", 402, 874)
    assert any(element["name"] == long for element in screen["elements"]), "a name is never cut"
    button = next(element for element in screen["elements"] if element["name"] == "General")
    assert button["kind"] == "button" and re.fullmatch(r"e\d+", button["ref"]) and button["state"] == []
    frame = button["frame"]
    assert frame["x"] <= button["x"] <= frame["x"] + frame["w"] and frame["y"] <= button["y"] <= frame["y"] + frame["h"]
    assert screen["unlisted"] == 0 and screen["modal"] is False and screen["digest"]
    again = await bench.ask("sim_snapshot", {"mode": "diff"})
    assert again["changed"] is False and again["screen"] == screen, "whole, though the text says only what changed"
    assert await bench.refused("sim_snapshot", {"mode": "half"}) == "bad_arguments"
    view = Bench(tmp_path / "view", idb=FakeConnector("idb", capabilities=VIEW_ONLY))
    assert await view.refused("sim_snapshot", {}) == "unsupported"


async def test_a_screen_nothing_can_read_is_unreadable(tmp_path: Path) -> None:
    engine = FakeEngine()
    bench = Bench(tmp_path, engine)
    await bench.rig.up()
    engine.accessibility_errors.append(ConnectorError("the companion went away"))
    assert await bench.refused("sim_snapshot", {}) == "unreadable"


async def test_steps_say_what_each_did_and_a_failed_one_why(tmp_path: Path) -> None:
    bench = Bench(tmp_path, FakeEngine())
    screen = (await bench.ask("sim_snapshot", {}))["screen"]
    general = next(element["ref"] for element in screen["elements"] if element["name"] == "General")
    played = await bench.ask("sim_act", {"steps": [{"tap": general}, {"pause": 10}], "wait": {"for": "General"}})
    assert [(step["step"], step["kind"], step["ok"]) for step in played["steps"]] == [
        (1, "tap", True),
        (2, "pause", True),
    ]
    assert played["steps"][0]["did"].startswith(f'tap {general} "General"')
    assert played["completed_steps"] == 2 and played["wait_met"] is True and played["wait"]["met"] is True
    assert played["screen"]["elements"]
    failed = await bench.ask("sim_act", {"steps": [{"tap": general}, {"tap": "e999"}], "snapshot": "none"})
    assert failed["failed_step"] == 2 and failed["steps"][1]["refused"]["code"] == "not_found"
    assert failed["wait"] is None and failed["screen"] is None
    late = await bench.ask("sim_act", {"steps": [{"pause": 0}], "wait": {"for": "Nowhere", "timeout_ms": 1000}})
    assert late["wait_met"] is False and late["wait"]["met"] is False and late["wait"]["said"]
    assert await bench.refused("sim_act", {"steps": [{"fly": "e1"}]}) == "bad_arguments"
    assert await bench.refused("sim_act", {"steps": [{"tap": "e1"}], "wait": {"for": 7}}) == "bad_arguments"
    observed = dataclasses.replace(
        bench.rig.config.get(CALLER.scope), agent_observe=True, agent_observe_words="general"
    )
    kept = await bench.ask("sim_act", {"steps": [{"tap": general}], "snapshot": "none"}, config=observed)
    assert kept["steps"][0]["refused"]["code"] == "not_allowed"
    instance = bench.rig.manager.instance(CALLER.scope)
    assert instance is not None
    instance.busy = "testing"
    assert await bench.refused("sim_act", {"steps": [{"tap": general}]}) == "busy"


async def test_a_picture_says_its_size_what_it_shows_and_where_it_was_saved(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    found = await bench.ask("sim_screenshot", {"save_to": "look", "frames": 2, "return_image": False})
    assert [Path(shot["saved"]).name for shot in found["pictures"]] == ["look-1.jpg", "look-2.jpg"]
    assert found["pictures"][0]["shows"] == {"x": 0, "y": 0, "w": 402, "h": 874}
    assert found["pictures"][0]["width_px"] > 0 and found["device"]["udid"] == made(1)
    part = await bench.ask("sim_screenshot", {"region": {"x": 10, "y": 20, "w": 30, "h": 40}})
    assert part["pictures"][0]["saved"] is None and part["pictures"][0]["shows"]["w"] == 30
    assert await bench.refused("sim_screenshot", {"save_to": "/etc/look"}) == "not_allowed"
    assert await bench.refused("sim_screenshot", {"width": 7}) == "bad_arguments"
    assert await bench.refused("sim_screenshot", {"press": "e999"}) in ("not_found", "unsupported")


async def test_an_apps_answers_name_it_its_process_and_its_log(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    launched = await bench.ask("sim_app", {"action": "launch", "bundle_id": BUNDLE})
    assert (launched["bundle_id"], launched["pid"], launched["already_running"]) == (BUNDLE, 81234, False)
    assert (await bench.ask("sim_app", {"action": "launch", "bundle_id": BUNDLE}))["already_running"] is True
    ended = await bench.ask("sim_app", {"action": "terminate", "bundle_id": BUNDLE})
    assert ended["bundle_id"] == BUNDLE and isinstance(ended["was_running"], bool)
    assert (await bench.ask("sim_app", {"action": "open_url", "url": "https://example.com"}))["url"]
    assert isinstance((await bench.ask("sim_app", {"action": "logs"}))["lines"], list)
    bench.rig.xcrun.on("simctl", "get_app_container", rc=2, err="No such file or directory")
    assert (await bench.ask("sim_app", {"action": "info", "bundle_id": BUNDLE}))["installed"] is False
    assert await bench.refused("sim_app", {"action": "launch", "bundle_id": "no spaces"}) == "bad_arguments"
    assert await bench.refused("sim_app", {"action": "open_url", "url": "file:///etc"}) == "not_allowed"
    assert await bench.refused("sim_app", {"action": "install", "path": "/nowhere.app"}) == "not_found"
    bench.rig.xcrun.on("simctl", "launch", rc=4, err="The request was denied")
    assert await bench.refused("sim_app", {"action": "launch", "bundle_id": "com.example.gone"}) == "failed"


async def test_a_recording_says_when_it_runs_and_which_files_it_left(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    assert (await bench.ask("sim_record", {}))["recording"] is None
    started = (await bench.ask("sim_record", {"action": "start"}))["started"]
    assert started["device"]["udid"] == made(1) and started["format"] == "mp4" and started["region"] is False
    assert (await bench.ask("sim_record", {"action": "status"}))["recording"]["by"] == CALLER.title
    stopped = (await bench.ask("sim_record", {"action": "stop"}))["stopped"]
    kept = stopped["recording"]["files"][0]
    assert kept["format"] == "mp4" and kept["bytes"] == 2_500_000 and kept["path"].endswith(".mp4")
    listed = await bench.ask("sim_record", {"action": "list"})
    assert [recording["id"] for recording in listed["recordings"]] == [stopped["recording"]["id"]]
    assert listed["rendering"] == []
    assert await bench.refused("sim_record", {"action": "rewind"}) == "bad_arguments"
    await bench.rig.manager.stop(CALLER.scope)
    assert await bench.refused("sim_record", {"action": "stop"}) == "not_found"
    assert await bench.refused("sim_record", {}, recordings=None) == "unsupported"


async def test_motion_adds_the_steps_it_played_to_its_report(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    steps = [{"tap": [100, 200]}]
    report = await bench.ask("sim_motion", {"steps": steps, "evidence": False, "max_ms": 500, "settle_ms": 100})
    assert report["motion"] and report["steps"][0]["ok"] is True
    without = await bench.use("sim_motion", {"steps": steps, "evidence": False, "max_ms": 500}, fields=False)
    assert "steps" not in without["structuredContent"]
    assert await bench.refused("sim_motion", {"expect": "smooth"}) == "bad_arguments"
    assert await bench.refused("sim_motion", {"track": {"a": {"ref": "e99"}}}) == "not_found"


async def test_a_web_page_an_audit_a_sweep_and_a_comparison_keep_their_fields_and_give_codes(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    assert (await bench.ask("sim_web", {"action": "pages"}))["pages"][0]["id"] == CART.id
    assert await bench.refused("sim_web", {"action": "read"}) == "bad_arguments"
    assert await bench.refused("sim_web", {"action": "eval", "expression": "1"}) == "not_allowed"
    audited = await bench.ask("sim_audit", {"checks": "native"})
    assert isinstance(audited["findings"], list) and audited["min_target"] == 44
    assert await bench.refused("sim_audit", {"checks": "some"}) == "bad_arguments"
    assert await bench.refused("sim_matrix", {}) == "bad_arguments"
    assert await bench.refused("sim_matrix", {"orientation": ["portrait"]}) == "unsupported"
    assert await bench.refused("sim_compare", {"reference": "home"}) == "not_found"
    saved = await bench.ask("sim_compare", {"reference": "home", "save_baseline": True})
    assert saved["reference"].endswith("home.png")
    assert await bench.refused("sim_compare", {"reference": "home", "save_baseline": True}) == "not_allowed"
    assert (await bench.ask("sim_compare", {"reference": "home"}))["passed"] is True


async def test_a_build_says_its_problems_and_a_test_run_its_counts_and_failures(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    built = await bench.ask("sim_build_run", {})
    assert built["state"] == "succeeded" and built["launched"] and built["bundle_id"] == BUNDLE
    assert built["problems"]["error_count"] == 0 and built["tests"] is None and built["not_launched"] is None
    bench.rig.xcrun.on("xcresulttool", "get", "build-results", out=fixture("xcresult-build-broken.json"))
    broken = await bench.ask("sim_build_run", {})
    first = broken["problems"]["errors"][0]
    assert broken["state"] == "failed" and broken["problems"]["error_count"] >= 1
    assert first["message"] and first["file"] and first["line"] >= 1
    tested = await bench.ask("sim_test", {})
    assert tested["problems"] is None and tested["tests"]["failed"] == len(tested["tests"]["failures"]) == 1
    failure = tested["tests"]["failures"][0]
    assert failure["test"].count("/") == 2 and failure["message"] and failure["attempts"] == 1
    assert await bench.refused("sim_build_run", {"build_id": "b99"}) == "not_found"
    assert await bench.refused("sim_test", {}, shells_allowed=False) == "not_allowed"
    assert await bench.refused("sim_build_run", {"scheme": "Nope"}) == "build_refused"


async def test_a_build_that_could_not_be_launched_says_why(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    bench.rig.xcrun.on("simctl", "install", rc=1, err="no space left")
    built = await bench.ask("sim_build_run", {})
    assert built["state"] == "succeeded" and built["launched"] is False and "no space left" in built["not_launched"]


async def test_a_build_still_running_has_found_nothing_yet(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    bench.process = FakeProcess(5001)
    running = await bench.ask("sim_build_run", {"wait_s": 0})
    assert running["state"] == "running" and running["problems"] is None and running["log"].endswith(".log")
    assert await bench.refused("sim_build_run", {}) == "busy"
    bench.process.finish(0)
    await bench.use("sim_build_run", {"build_id": running["build_id"]})
    assert build_fields(bench.builds.known(running["build_id"]))["problems"] is not None


async def test_a_tool_that_is_not_there_and_arguments_that_are_none_have_codes(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    assert await bench.refused("sim_fly", {}) == "no_such_tool"
    assert await bench.refused("sim_snapshot", ["full"]) == "bad_arguments"


async def test_a_device_shut_down_outside_answers_so(tmp_path: Path) -> None:
    bench = Bench(tmp_path)
    await bench.rig.up()
    bench.rig.set_state(made(1), "Shutdown")
    bench.rig.xcrun.on("simctl", "launch", rc=149, err="Unable to lookup in current state: Shutdown")
    assert await bench.refused("sim_app", {"action": "launch", "bundle_id": BUNDLE}) == "shut_down"


def test_a_code_nobody_gave_is_the_default() -> None:
    assert code_of(ActionError("no")) == "refused" and code_of(ToolRefused("no")) == "bad_arguments"
    assert code_of(BuildRefused("no")) == "build_refused" and code_of(BuildRefused("no", "busy")) == "busy"
    assert code_of(ValueError("no"), "failed") == "failed"
    odd = ConnectorError("no")
    odd.code = "made up"  # type: ignore[attr-defined]
    assert code_of(odd) == "refused"


# -- without asking --------------------------------------------------------------------------------------------------

Calls = list[tuple[str, dict[str, Any]]]
SAME: Calls = [
    ("sim_device", {}),
    ("sim_device", {"action": "list"}),
    ("sim_device", {"action": "boot"}),
    ("sim_device", {"action": "info"}),
    ("sim_device", {"action": "health"}),
    ("sim_device", {"action": "state"}),
    ("sim_device", {"action": "choose", "udid": made(1)}),
    ("sim_device", {"action": "appearance", "mode": "dark"}),
    ("sim_device", {"action": "fly"}),
    ("sim_snapshot", {"mode": "full"}),
    ("sim_snapshot", {}),
    ("sim_screenshot", {}),
    ("sim_screenshot", {"width": 1}),
    ("sim_act", {"steps": [{"tap": [100, 200]}], "wait": {"settle_ms": 300}}),
    ("sim_act", {"steps": [{"tap": "e99"}]}),
    ("sim_app", {"action": "launch", "bundle_id": BUNDLE}),
    ("sim_app", {"action": "terminate", "bundle_id": BUNDLE}),
    ("sim_app", {"action": "logs"}),
    ("sim_app", {"action": "open_url", "url": "file:///etc"}),
    ("sim_record", {}),
    ("sim_record", {"action": "start"}),
    ("sim_record", {"action": "stop"}),
    ("sim_record", {"action": "list"}),
    ("sim_web", {"action": "pages"}),
    ("sim_audit", {"checks": "native"}),
    ("sim_compare", {"reference": "home"}),
    ("sim_build_run", {}),
    ("sim_test", {}),
    ("sim_build_run", {"build_id": "b99"}),
    ("sim_device", {"action": "stop"}),
    ("sim_fly", {}),
]
#: The tools whose answers always had fields.
ALWAYS = {"sim_act", "sim_motion", "sim_web", "sim_audit", "sim_matrix", "sim_compare", "sim_build_run", "sim_test"}


async def answers(folder: Path, *, fields: bool) -> list[Result]:
    bench = Bench(folder)
    return [await bench.use(name, arguments, fields=fields) for name, arguments in SAME]


async def test_the_text_is_the_same_with_fields_and_nothing_is_added_without_asking(tmp_path: Path) -> None:
    def plain(result: Result, folder: Path) -> str:
        # A recording and a log are named by the time they began.
        return re.sub(
            r"\d{4}-?\d\d-?\d\d[-_ ][\d-]+", "<when>", repr(result["content"]).replace(str(folder), "<folder>")
        )

    without = await answers(tmp_path / "a", fields=False)
    asked = await answers(tmp_path / "b", fields=True)
    for (name, arguments), was, now in zip(SAME, without, asked, strict=True):
        assert plain(was, tmp_path / "a") == plain(now, tmp_path / "b"), (name, arguments)
        assert was["isError"] == now["isError"]
        assert isinstance(now["structuredContent"], dict), (name, arguments)
        data = was.get("structuredContent")
        assert data is None or (name in ALWAYS and "refused" not in data and "screen" not in data), (name, arguments)


# -- the whole of it, without a word of text ---------------------------------------------------------------------------


async def test_a_script_plays_and_checks_a_screen_without_reading_a_word_of_text(tmp_path: Path) -> None:
    bench = Bench(tmp_path, FakeEngine())

    async def call(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = await bench.use(name, arguments)
        result.pop("content")
        return dict(result["structuredContent"])

    screen = (await call("sim_snapshot", {}))["screen"]
    target = [e for e in screen["elements"] if (e["kind"], e["name"]) == ("button", "General") and not e["covered_by"]]
    assert len(target) == 1
    done = await call("sim_act", {"steps": [{"tap": target[0]["ref"]}]})
    assert done["failed_step"] is None and all(step["ok"] for step in done["steps"])
    assert any(e["name"] == "General" and "disabled" not in e["state"] for e in done["screen"]["elements"])
    assert len(bench.engine.hid_events) > 0
