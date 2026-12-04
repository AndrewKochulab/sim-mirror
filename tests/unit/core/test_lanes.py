# SPDX-License-Identifier: Apache-2.0
"""Lanes: several agents of one connection, each with a device, a folder, snapshots and a pointer of its own -- told
about and held off each other's devices as two connections are, and let go of with the connection."""

from __future__ import annotations

from pathlib import Path

import pytest

from sim_mirror.core.lanes import LANE_MAX, NOT_A_LANE, InvalidLane, in_lane, lane_arg, of_connection
from sim_mirror.core.runtime import Runtime
from sim_mirror.seams import Caller
from sim_mirror.testing.fakes import BOOTED_UDID, fixture_udid, no_wait
from sim_mirror.testing.rig import DeviceRig, scope
from sim_mirror.testing.vision import FakeTextRecognizer

CONNECTION = Caller(scope("tp-1"), key="agent-a", title="Claude Code #aaaa", roots=(Path("/work/app"),))
PRO_MAX = fixture_udid("iPhone 17 Pro Max")
LAUNCH = {"action": "launch", "bundle_id": "com.example.demo"}


def runtime_over(rig: DeviceRig) -> Runtime:
    return Runtime.build(
        config=rig.config,
        state=rig.state,
        memory=rig.memory,
        policy=rig.policy,
        copy=rig.copy,
        registry=rig.registry,
        claims=rig.claims,
        xcrun=rig.xcrun,
        vision=FakeTextRecognizer(),
        clock=rig.clock,
        sleep=no_wait,
        platform="darwin",
    )


def said(result: dict[str, object]) -> str:
    content = result["content"]
    assert isinstance(content, list)
    return str(content[0]["text"])


def lane(name: str) -> Caller:
    laned, _ = in_lane(CONNECTION, {"lane": name})
    return laned


def launched_on(rig: DeviceRig) -> list[str]:
    return [argv[2] for argv in rig.argv() if argv[:2] == ("simctl", "launch")]


# -- names -----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["lane-a", "A", "sub_agent.2", "x" * LANE_MAX])
def test_a_lane_is_letters_digits_dots_dashes_and_underscores(name: str) -> None:
    assert lane_arg(name) == name


@pytest.mark.parametrize("value", ["", "x" * (LANE_MAX + 1), "lane a", "lane/a", "lane~a", "lané", 3, True, ["a"]])
def test_anything_else_is_refused_saying_what_a_lane_is(value: object) -> None:
    with pytest.raises(InvalidLane, match=r"such as lane-a$"):
        lane_arg(value)


def test_a_call_in_a_lane_is_made_by_an_agent_of_its_own_and_one_in_none_by_the_connection() -> None:
    laned, arguments = in_lane(CONNECTION, {"action": "info", "lane": "lane-a"})
    assert arguments == {"action": "info"}, "the tools never see it"
    assert (laned.key, laned.title, laned.lane) == ("agent-a~lane-a", "Claude Code #aaaa · lane-a", "lane-a")
    assert (laned.scope, laned.roots, laned.home) == (CONNECTION.scope, CONNECTION.roots, CONNECTION.home)
    assert in_lane(CONNECTION, {"action": "info"}) == (CONNECTION, {"action": "info"})
    assert in_lane(CONNECTION, {"lane": None}) == (CONNECTION, {}), "null is no lane"
    assert in_lane(CONNECTION, "not an object") == (CONNECTION, "not an object"), "left for the registry to refuse"


def test_a_connection_is_its_own_agent_and_each_of_its_lanes_and_no_other_connection() -> None:
    assert of_connection("agent-a", "agent-a") and of_connection("agent-a~lane-a", "agent-a")
    assert not of_connection("agent-ab", "agent-a") and not of_connection("agent-b~agent-a", "agent-a")


# -- in the runtime ----------------------------------------------------------------------------------------------------


async def test_a_lane_that_is_no_lanes_name_is_refused_before_anything_runs(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    runtime = runtime_over(rig)
    refused = await runtime.call(CONNECTION, "sim_app", {**LAUNCH, "lane": "lane a"})
    assert refused["isError"] is True and said(refused) == NOT_A_LANE
    assert launched_on(rig) == [] and not runtime.selections.is_live("agent-a~lane a")


async def test_each_lane_of_one_connection_works_on_a_device_of_its_own_and_is_named_by_its_lane(
    tmp_path: Path,
) -> None:
    rig = DeviceRig(tmp_path)
    runtime = runtime_over(rig)
    rig.memory.choose(CONNECTION.scope, False, BOOTED_UDID)
    a, b = lane("lane-a"), lane("lane-b")
    assert (await runtime.call(CONNECTION, "sim_snapshot", {"lane": "lane-b"}))["isError"] is False
    assert runtime.selections.of(b) == BOOTED_UDID and runtime.selections.of(CONNECTION) is None
    rig.clock.now += 10
    first = await runtime.call(CONNECTION, "sim_snapshot", {"lane": "lane-a"})
    assert said(first).startswith("note: Claude Code #aaaa · lane-b works on this device (last call 10 s ago)")
    chose = await runtime.call(CONNECTION, "sim_device", {"action": "choose", "udid": PRO_MAX, "lane": "lane-a"})
    assert chose["isError"] is False and said(chose).endswith("\nfor you alone; other agents keep theirs")
    assert runtime.selections.of(a) == PRO_MAX and runtime.selections.of(b) == BOOTED_UDID
    assert rig.memory.assigned(CONNECTION.scope, False) == BOOTED_UDID, "the project's own did not move"
    assert (await runtime.call(CONNECTION, "sim_app", {**LAUNCH, "lane": "lane-b"}))["isError"] is False
    assert (await runtime.call(CONNECTION, "sim_app", {**LAUNCH, "lane": "lane-a"}))["isError"] is False
    assert launched_on(rig) == [BOOTED_UDID, PRO_MAX], "each launches on its own device"
    info = said(await runtime.call(CONNECTION, "sim_device", {"action": "info", "lane": "lane-a"}))
    assert info.startswith("iPhone 17 Pro Max") and "\nagent: Claude Code #aaaa · lane-a\n" in info
    listed = said(await runtime.call(CONNECTION, "sim_device", {"action": "list", "lane": "lane-a"}))
    assert f"udid {PRO_MAX} · in use here" in listed
    assert f"udid {BOOTED_UDID} · used by Claude Code #aaaa · lane-b, last call 0 s ago" in listed
    mine = runtime.manager.instance(CONNECTION.scope, PRO_MAX)
    assert mine is not None and mine.driver is not None and mine.driver.key == "agent-a~lane-a"
    watching = mine.events.subscribe()
    await runtime.call(CONNECTION, "sim_snapshot", {"lane": "lane-a"})
    events = [event for _ in range(watching.qsize()) if (event := watching.get_nowait())["type"] == "agent"]
    assert events and events[0]["agent"] == {"key": "agent-a~lane-a", "title": "Claude Code #aaaa · lane-a"}


async def test_one_lane_cannot_change_a_device_another_lane_works_on_until_that_lane_goes_quiet(
    tmp_path: Path,
) -> None:
    rig = DeviceRig(tmp_path)
    rig.config.set(agent_idle_minutes=5)
    runtime = runtime_over(rig)
    rig.memory.choose(CONNECTION.scope, False, BOOTED_UDID)
    await runtime.call(CONNECTION, "sim_snapshot", {"lane": "lane-b"})
    await runtime.call(CONNECTION, "sim_device", {"action": "choose", "udid": PRO_MAX, "lane": "lane-a"})
    refused = await runtime.call(CONNECTION, "sim_device", {"action": "choose", "udid": PRO_MAX, "lane": "lane-b"})
    assert refused["isError"] is True and "Claude Code #aaaa · lane-a" in said(refused), "names the other lane"
    assert runtime.selections.of(lane("lane-b")) == BOOTED_UDID
    alone = await runtime.call(CONNECTION, "sim_app", LAUNCH)
    assert alone["isError"] is True and "Claude Code #aaaa · lane-b" in said(alone), "the connection's own is apart too"
    rig.clock.now += 5 * 60 + 121
    taken = await runtime.call(CONNECTION, "sim_device", {"action": "choose", "udid": PRO_MAX, "lane": "lane-b"})
    assert taken["isError"] is False, "each lane goes quiet on its own"


async def test_a_connection_ending_lets_go_of_every_lane_of_it_and_of_no_other_connection(tmp_path: Path) -> None:
    rig = DeviceRig(tmp_path)
    runtime = runtime_over(rig)
    rig.memory.choose(CONNECTION.scope, False, BOOTED_UDID)
    other = Caller(scope("tp-1"), key="agent-ab", title="Codex #abab")
    await runtime.call(other, "sim_snapshot", {"lane": "lane-a"})
    await runtime.call(CONNECTION, "sim_device", {"action": "choose", "udid": PRO_MAX, "lane": "lane-a"})
    runtime.folders.keep(lane("lane-a"), tmp_path / "demo-feature-x")
    runtime.folders.keep(lane("lane-b"), tmp_path / "demo-feature-y")
    runtime.selections.tell(lane("lane-b"), runtime.selections.on(BOOTED_UDID)[0])
    assert runtime.let_go("agent-a") == [PRO_MAX]
    assert runtime.selections.of(lane("lane-a")) is None and not runtime.selections.is_live("agent-a~lane-a")
    assert runtime.folders.of(lane("lane-a")) is None and runtime.folders.of(lane("lane-b")) is None
    assert runtime.selections._told == {}
    theirs, _ = in_lane(other, {"lane": "lane-a"})
    assert runtime.selections.of(theirs) == BOOTED_UDID, "a connection whose key only starts the same is another"
