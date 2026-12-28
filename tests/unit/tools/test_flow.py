# SPDX-License-Identifier: Apache-2.0
"""`sim_flow`: an agent finds, reads, writes and plays walkthroughs, and reads why one did not pass."""

from __future__ import annotations

import dataclasses
import time
from pathlib import Path
from typing import Any

import pytest
from tests.unit.flows.test_device_driver import WHO
from tests.unit.flows.test_runs import WRONG, Runs, add

from sim_mirror.seams import Caller
from sim_mirror.testing.rig import scope
from sim_mirror.tools import flow
from sim_mirror.tools.registry import ToolRegistry
from sim_mirror.tools.results import Result

FAULTY = "name: B\nsteps: [{pres: x}]\n"


class Agent(Runs):
    """An agent in a project's folder, calling the tool as the runtime does."""

    def __init__(self, root: Path) -> None:
        super().__init__(root)
        self.home = root / "Notes"
        self.home.mkdir(exist_ok=True)
        self.registry = ToolRegistry()

    async def use(self, action: str, *, who: Caller = WHO, **arguments: Any) -> Result:
        context = dataclasses.replace(self.runtime.tool_context(who), folder=self.home, fields=True)
        if action == "run":
            arguments = {"film": False, "wait_s": 20, **arguments}
        return await self.registry.call("sim_flow", {"action": action, **arguments}, context)

    async def said(self, action: str, *, error: bool = False, **arguments: Any) -> str:
        result = await self.use(action, **arguments)
        assert result["isError"] is error, result
        return str(result["content"][0]["text"])

    async def refused(self, action: str, **arguments: Any) -> tuple[str, str]:
        found = (await self.use(action, **arguments))["structuredContent"]["refused"]
        return found["code"], found["message"]


async def test_the_files_of_the_project_are_listed_with_what_is_wrong(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    assert "there is no walkthrough in" in await agent.said("list")
    agent.write("a.yaml", add("a"))
    agent.write("b.yaml", FAULTY + "x: y\n")
    said = await agent.said("list")
    assert "a.yaml: Add a · 3 steps · smoke" in said and "b.yaml: Line 2" in said and ", and " in said
    data = (await agent.use("list", path="walkthroughs"))["structuredContent"]
    assert data["folder"] == str(agent.folder) and [one["name"] for one in data["walkthroughs"]] == ["Add a", None]


async def test_a_long_list_is_cut_and_parts_and_runs_are_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    agent = Agent(tmp_path)
    agent.write("a.yaml", "name: A\nparts: {in: {file: in.yaml}}\nsteps: [{use: in}]\n")
    agent.write("b.yaml", add("b"))
    agent.write("in.yaml", "name: In\nsteps: [{see: New note}]\n")
    await agent.use("run", path="walkthroughs")
    monkeypatch.setattr(flow, "LISTED", 1)
    said = await agent.said("list")
    assert "… and 1 more" in said and "in.yaml: a part of another one" in said
    assert "run w1: walkthroughs, 2 walkthroughs: 2 passed" in said


async def test_a_file_is_written_whole_and_read_again(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    said = await agent.said("write", path="walkthroughs/new/a.yaml", text=add("a"))
    assert said == f"saved {agent.folder / 'new' / 'a.yaml'}: Add a, 3 steps"
    data = (await agent.use("read", path="walkthroughs/new/a.yaml"))["structuredContent"]
    assert data["text"] == add("a") and data["faults"] == []
    assert await agent.refused("write", path="walkthroughs/new/a.yaml", text=add("b")) == (
        "not_allowed",
        f"{agent.folder / 'new' / 'a.yaml'} is there already: overwrite: true replaces it",
    )
    await agent.said("write", path="walkthroughs/new/a.yaml", text=add("b"), overwrite=True)
    assert "Add b" in await agent.said("read", path="walkthroughs/new/a.yaml")


async def test_what_could_not_be_played_or_holds_a_secret_is_not_saved(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    for text, why in (
        (FAULTY, "nothing was saved. Line 2"),
        ("name: S\nsteps:\n  - type: {into: {field: Password}, text: hunter2-Xy9!}\n", "looks like a secret"),
        ("", "text is the whole file"),
    ):
        code, said = await agent.refused("write", path="a.yaml", text=text)
        assert code == "bad_arguments" and why in said
    assert not list(agent.home.rglob("*.yaml"))
    # A part that is not there yet is said, and the file is kept.
    said = await agent.said("write", path="a.yaml", text="name: A\nparts: {in: {file: in.yaml}}\nsteps: [{use: in}]\n")
    assert "but Line" in said and "in.yaml" in said
    assert "fault: Line" in await agent.said("read", path="a.yaml")


async def test_only_a_walkthrough_inside_the_project_is_written_or_read(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (agent.home / "link").symlink_to(outside)
    for path in ("../outside/a.yaml", str(outside / "a.yaml"), "link/a.yaml", str(agent.films / "a.yaml")):
        for action, more in (("write", {"text": add("a")}), ("read", {}), ("run", {})):
            code, said = await agent.refused(action, path=path, **more)
            assert code == "not_allowed" and "path must be inside" in said, (action, path)
    assert not list(outside.iterdir())
    (agent.home / "compose.yaml").write_text("services: {}\n", "utf-8")
    code, said = await agent.refused("write", path="compose.yaml", text=add("a"), overwrite=True)
    assert code == "not_allowed" and "is no walkthrough" in said
    assert (agent.home / "compose.yaml").read_text("utf-8") == "services: {}\n"
    assert (await agent.refused("read", path="compose.yaml"))[0] == "not_found"
    assert (await agent.refused("read", path="gone.yaml"))[0] == "not_found"
    assert "ends in .yaml or .yml" in (await agent.refused("write", path="a.txt", text=add("a")))[1]
    (agent.home / "folder.yaml").mkdir()
    assert (await agent.refused("write", path="folder.yaml", text=add("a"), overwrite=True))[0] == "not_allowed"
    assert (await agent.refused("read", path="folder.yaml"))[0] == "failed"
    for path in ("", "a\0b.yaml", "~nobody-here/a.yaml", 3):
        assert (await agent.refused("read", path=path))[0] == "bad_arguments"
    (agent.home / "bytes.yaml").write_bytes(b"steps: \xff\xfe\x00")
    assert (await agent.refused("read", path="bytes.yaml"))[0] == "failed"


async def test_a_file_that_cannot_be_saved_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(flow, "write_atomic", full)
    code, said = await Agent(tmp_path).refused("write", path="a.yaml", text=add("a"))
    assert code == "failed" and "No space left" in said


async def test_without_a_folder_of_its_own_nothing_is_reached(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    context = dataclasses.replace(agent.runtime.tool_context(WHO), folder=None, fields=True)
    result = await agent.registry.call("sim_flow", {"action": "list"}, context)
    assert result["structuredContent"]["refused"]["code"] == "not_allowed"
    alone = dataclasses.replace(context, folder=agent.home, walkthroughs=None)
    result = await agent.registry.call("sim_flow", {"action": "status", "run_id": "w1"}, alone)
    assert result["structuredContent"]["refused"]["code"] == "unsupported"


async def test_an_agent_plays_a_folder_and_reads_why_one_did_not_pass(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    agent.write("a.yaml", add("a"))
    agent.write("b.yaml", WRONG)
    said = await agent.said("run", error=True, path="walkthroughs", retry=0, seed=5)
    assert "2 walkthroughs: 1 passed, 1 failed" in said and "Nothing like it" in said and "picture: " in said
    assert "Add a (" not in said and "results: " in said
    result = await agent.use("result", run_id="w1", return_image=True)
    assert [one["type"] for one in result["content"]] == ["text", "image"]
    data = result["structuredContent"]
    assert (data["run_id"], data["seed"], data["exit_code"]) == ("w1", 5, 1)
    assert "Add a (a.yaml)" in await agent.said("result", error=True, run_id="w1", number=1)
    assert (await agent.refused("result", run_id="w1", number=1, return_image=True))[0] == "not_found"
    for path in Path(data["folder"]).glob("pictures/*"):
        path.unlink()
    assert (await agent.refused("result", run_id="w1", return_image=True))[0] == "failed"
    assert (await agent.refused("result", run_id="w9"))[0] == "not_found"
    assert (await agent.refused("result", run_id="w1", number=3))[0] == "bad_arguments"


async def test_one_that_passed_is_no_error_and_a_fault_is_said_with_its_line(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    path = str(agent.write("a.yaml", add("a")))
    assert "1 walkthrough: 1 passed" in await agent.said("run", path=path, tags=["smoke"])
    assert "None of them has" in await agent.said("run", error=True, path=str(agent.write("c.yaml", WRONG)), tags=["x"])
    assert "b.yaml, line 2:" in await agent.said("run", error=True, path=str(agent.write("b.yaml", FAULTY)))


async def test_a_long_run_answers_with_its_id_and_is_asked_about_and_stopped(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    agent.write("a.yaml", WRONG.replace("1s", "10m"))
    said = await agent.said("run", path="walkthroughs", wait_s=0)
    assert said.startswith("run w1 goes on: 0 of 1 played") and "sim_flow status with run_id w1" in said
    assert "0 of 1 played" in await agent.said("status", run_id="w1")
    assert (await agent.refused("result", run_id="w1"))[0] == "not_ready"
    other = Caller(scope(), key="other", title="Another agent")
    assert (await agent.refused("stop", run_id="w1", who=other))[0] == "held"
    assert (await agent.refused("status", run_id="w1", who=Caller(scope("else"), "x", "X")))[0] == "not_found"
    assert "it is being stopped" in await agent.said("stop", run_id="w1", wait_s=0)
    said = await agent.said("stop", error=True, run_id="w1", who=other, steal=True)
    assert "1 not judged" in said and "stopped" in await agent.said("list")


async def test_observe_mode_plays_nothing_until_it_is_confirmed(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    agent.rig.config.set(agent_observe=True)
    agent.write("a.yaml", add("a"))
    code, said = await agent.refused("run", path="walkthroughs")
    assert code == "not_allowed" and "confirm: true" in said and not agent.app.presses
    assert agent.runtime.walkthroughs.of(scope()) == []
    assert "1 passed" in await agent.said("run", path="walkthroughs", confirm=True)
    # To look at files and to write one touches no device.
    await agent.said("write", path="b.yaml", text=add("b"))


async def test_each_yes_is_for_one_thing_and_a_secret_is_nobody_s_to_read(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    agent.rig.config.set(agent_observe=True)
    agent.write("a.yaml", add("a"))
    for more, links, stays in (({}, set(), False), ({"open_links": ["tel"], "may_stay": True}, {"tel"}, True)):
        await agent.use("run", path="walkthroughs", confirm=True, **more)
        order = agent.runtime.walkthroughs.of(scope())[-1].order
        # To play where agents only observe is no yes to calls and messages.
        assert (set(order.open_links), order.may_stay, dict(order.secrets)) == (links, stays, {})
    code, said = await agent.refused("run", path="walkthroughs", confirm=True, open_links=["tel:1"])
    assert code == "bad_arguments" and "kinds of links" in said


async def test_a_picture_of_a_run_that_was_given_secrets_is_not_shown_to_an_agent(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    agent.write("a.yaml", WRONG)
    for secrets, shown in (({"WORD": "swordfish-77"}, False), ({}, True)):
        run = await agent.run(secrets=secrets)
        result = await agent.use("result", run_id=run.id)
        assert ("picture: " in result["content"][0]["text"]) is shown
        pictured = await agent.use("result", run_id=run.id, return_image=True)
        assert any(one["type"] == "image" for one in pictured["content"]) is shown
        if not shown:
            assert pictured["structuredContent"]["refused"]["code"] == "not_allowed"


async def test_a_build_server_s_file_is_not_replaced_and_a_walkthrough_with_a_fault_is(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    others = {
        "azure-pipelines.yml": "name: n\nsteps:\n- script: make test\n- checkout: self\n",
        "cloudbuild.yaml": "steps:\n- name: docker\n  args: [build, .]\n",
        "types.yml": "steps:\n  - type: run\n    open: x\n  - use: y\n",
        "broken.yml": "steps:\n  - script: [\n",
    }
    for name, text in others.items():
        (agent.home / name).write_text(text, "utf-8")
        code, said = await agent.refused("write", path=name, text=add("a"), overwrite=True)
        assert code == "not_allowed" and "is no walkthrough" in said
        assert (agent.home / name).read_text("utf-8") == text
    mine = (
        add("b"),
        "steps:\n  - press: x\n    se: y\n",
        "steps: [{see: x}, {pres: y}]\n",
        "steps:\n  - relaunch\n  - [\n",
    )
    for text in mine:
        (agent.home / "mine.yaml").write_text(text, "utf-8")
        await agent.said("write", path="mine.yaml", text=add("a"), overwrite=True)


async def test_what_is_asked_wrongly_is_refused(tmp_path: Path) -> None:
    agent = Agent(tmp_path)
    agent.write("a.yaml", add("a"))
    for more in ({"tags": "smoke"}, {"tags": [1]}, {"seed": -1}, {"retry": 9}, {"film": 1}, {"confirm": "yes"}):
        assert (await agent.refused("run", path="walkthroughs", **more))[0] == "bad_arguments", more
    assert (await agent.refused("play"))[0] == "bad_arguments"


def test_a_file_of_empty_lines_is_looked_at_at_once() -> None:
    """Whoever writes over a file asks what it is, and nobody else is answered meanwhile."""
    began = time.monotonic()
    assert flow._OWN.search("steps:\n" + "\n" * 100_000 + "x") is None
    assert time.monotonic() - began < 2
    assert flow._OWN.search("steps:\n\n  - press: { button: Save }\n")
