# SPDX-License-Identifier: Apache-2.0
"""A file or a folder played from its first walkthrough to its last, with a results folder."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from tests.unit.flows.test_device_driver import APP, FILE, WHO, Bench

from sim_mirror.core.drivers import Held
from sim_mirror.core.recordings import RecordingOptions, RecordingRefused, Recordings
from sim_mirror.flows import results as writing
from sim_mirror.flows import runs as running
from sim_mirror.flows.player import FlowPlayer
from sim_mirror.flows.runs import FlowOrder, FlowRun, RunRefused, places_of
from sim_mirror.seams import Caller
from sim_mirror.testing.recording import FakeRenderer, SimctlRecorder
from sim_mirror.testing.rig import scope
from sim_mirror.tools.results import ToolRefused

ADD = f"""\
name: Add {{name}}
app: {APP}
tags: [{{tag}}]
steps:
  - press: {{{{button: New note}}}}
    see: {{{{field: Title}}}}
  - type: {{{{into: {{{{field: Title}}}}, text: "{{text}}"}}}}
  - press: {{{{button: Save}}}}
    see: {{{{text: "{{text}}"}}}}
"""
WRONG = f"name: Wrong\napp: {APP}\nsteps:\n  - see: Nothing like it\n    within: 1s\n"


def add(name: str, text: str = "Milk", tag: str = "smoke") -> str:
    return ADD.format(name=name, text=text, tag=tag)


class Runs(Bench):
    """A bench with a folder of walkthroughs and a recorder."""

    def __init__(self, root: Path, kind: str = "simulator") -> None:
        super().__init__(root, kind)
        self.folder = root / "Notes" / "walkthroughs"
        self.films = root / "Movies"
        self.runtime.recordings = Recordings(
            FakeRenderer(sizes={"mp4": 1000}),
            tool_recorder=SimctlRecorder(),
            folder_for=lambda config: self.films,
        )
        self.results = root / "results"

    def write(self, name: str, text: str) -> Path:
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
        return path

    async def begin(self, path: Path | None = None, **more: Any) -> FlowRun:
        order = FlowOrder(path or self.folder, **{"results": self.results, "film": False, **more})
        return await self.runtime.walkthroughs.start(WHO, order)

    async def run(self, path: Path | None = None, **more: Any) -> FlowRun:
        run = await self.begin(path, **more)
        await self.runtime.walkthroughs.wait(run, 20)
        assert run.over, run.lines
        return run

    def result(self) -> dict[str, Any]:
        found = json.loads((self.results / "result.json").read_text("utf-8"))
        assert isinstance(found, dict)
        return found


async def test_a_folder_is_played_on_a_device_that_was_off_with_no_viewer_and_no_agent(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    bench.write("b.yaml", add("b", "Bread"))
    run = await bench.run()
    assert run.exit_code == 0, run.lines
    assert run.lines[0] == f"On {bench.instance.name}" and run.lines[-1] == "Passed. 3 steps, 2 things checked"
    found = bench.result()
    assert [one["file"] for one in found["played"]] == ["a.yaml", "b.yaml"] and found["state"] == "ended"
    assert found["device"]["udid"] == bench.udid and found["counts"]["passed"] == 2
    assert (bench.results / "junit.xml").is_file()
    # The device is nobody's afterwards.
    assert bench.instance.driver is None


async def test_one_that_failed_leaves_its_picture_and_its_log_and_the_rest_goes_on(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", WRONG)
    bench.write("b.yaml", add("b"))
    run = await bench.run()
    assert run.exit_code == 1
    [wrong, right] = bench.result()["played"]
    assert (wrong["outcome"], right["outcome"]) == ("failed", "passed")
    assert (bench.results / wrong["tries"][0]["picture"]).is_file()


async def test_a_file_with_a_fault_and_nothing_is_played(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    bench.write("b.yaml", "name: B\nsteps: [{pres: x}]\n")
    run = await bench.run()
    assert run.exit_code == 2 and run.task is None and not bench.app.presses
    assert bench.result()["faulty"][0]["file"] == "b.yaml"


async def test_with_no_device_chosen_none_is_made_and_it_says_which_there_are(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.rig.memory.forget(scope(), False)
    bench.write("a.yaml", add("a"))
    run = await bench.run()
    assert run.exit_code == 3 and "udid" in run.ran.why and not bench.runtime.manager.instances()
    assert bench.result()["played"][0]["cause"] == "no_device"


async def test_a_device_is_named_by_its_name_or_its_udid(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.rig.memory.forget(scope(), False)
    bench.write("a.yaml", add("a"))
    listed = await bench.runtime.manager.devices(scope())
    one = next(one for one in listed if sum(other["name"] == one["name"] for other in listed) == 1)
    assert (await bench.run(device=one["name"].upper())).exit_code == 0
    assert (await bench.run(device=one["udid"])).ran.device["udid"] == one["udid"]
    gone = await bench.run(device="iPhone 1")
    assert gone.exit_code == 3 and "there is no device iPhone 1" in gone.ran.why
    twin = next(iter(bench.rig.devices["devices"].values()))[0]
    for devices in bench.rig.devices["devices"].values():
        for device in devices:
            device["name"] = twin["name"]
    several = await bench.run(device=twin["name"])
    assert several.exit_code == 3 and "Name one by its udid" in several.ran.why


async def test_a_person_s_touch_ends_the_whole_run(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    bench.write("b.yaml", add("b"))
    bench.app.pressed = lambda name: bench.instance.touched(bench.rig.clock())
    run = await bench.run()
    assert run.exit_code == 4 and len(run.ran.played) == 1 and "person" in run.ran.why
    assert bench.result()["counts"] == {"passed": 0, "failed": 0, "flaky": 0, "not_judged": 2}


async def test_it_is_stopped_before_the_next_thing_and_says_what_was_not_played(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    for name in "abc":
        bench.write(f"{name}.yaml", add(name))
    run = await bench.begin()
    bench.app.pressed = lambda name: bench.runtime.walkthroughs.stop(run)
    await bench.runtime.walkthroughs.wait(run, 20)
    assert run.ran.state == "stopped" and run.exit_code == 4 and bench.app.presses == ["New note"]
    assert "2 of 3 were not played" in (bench.results / "junit.xml").read_text("utf-8")
    assert bench.instance.driver is None


async def test_stopped_before_the_device_was_there_nothing_is_played(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    run = await bench.begin()
    bench.runtime.walkthroughs.stop(run)
    await bench.runtime.walkthroughs.wait(run, 20)
    assert run.ran.state == "stopped" and run.exit_code != 0 and not bench.app.presses


async def test_a_run_nobody_asks_about_any_more_ends(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    for name in "abc":
        bench.write(f"{name}.yaml", WRONG)
    run = await bench.begin(watched=True)
    run.asked_at -= running.WATCH_S
    await bench.runtime.walkthroughs.wait(run, 20)
    assert run.ran.state == "stopped" and run.exit_code != 0


async def test_when_simmirror_ends_the_device_is_let_go_and_the_result_says_so(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", WRONG.replace("1s", "10m"))
    run = await bench.begin()
    while run.player is None:
        await asyncio.sleep(0)
    await bench.runtime.walkthroughs.shutdown()
    assert run.over and run.exit_code == 4 and bench.result()["why"] == "SimMirror ended meanwhile"
    assert bench.instance.driver is None


async def test_what_goes_wrong_in_the_run_itself_is_never_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))

    async def broken(*_: object) -> None:
        raise RuntimeError("cannot type swordfish-77")

    monkeypatch.setattr(bench.runtime.walkthroughs, "_one", broken)
    run = await bench.run()
    assert run.exit_code == 4 and run.ran.why == "the run itself failed: RuntimeError" and bench.instance.driver is None
    # Where it went wrong is in the log, and what it said, which may hold a secret, is nowhere.
    assert "in broken" in caplog.text and "swordfish-77\n" not in caplog.text
    assert "swordfish" not in (bench.results / "result.json").read_text("utf-8")


async def test_the_device_stays_the_run_s_while_a_film_is_written(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    bench.write("b.yaml", add("b"))
    other, held = Caller(scope(), key="other", title="Another agent"), []
    stop = bench.runtime.recordings.stop

    async def slow(instance: Any, **more: Any) -> Any:
        try:
            bench.runtime.hold(other, instance, steal=False)
        except Held as exc:
            held.append(str(exc))
        return await stop(instance, **more)

    bench.runtime.recordings.stop = slow  # type: ignore[method-assign]
    run = await bench.run(film=True)
    assert run.exit_code == 0 and len(held) == 2, run.lines
    films = [one["film"] for one in bench.result()["played"]]
    assert films == ["films/001-add-a.mp4", "films/002-add-b.mp4"]
    assert all((bench.results / film).is_file() for film in films) and any("Recording: " in line for line in run.lines)
    # The recordings folder is not filled with what stands in the results.
    assert not list(bench.films.glob("*.mp4"))


async def test_a_film_that_does_not_fit_into_the_results_stays_with_the_recordings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError(28, "No space left on device")

    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    monkeypatch.setattr("sim_mirror.flows.results.shutil.copyfile", full)
    run = await bench.run(film=True)
    assert run.exit_code == 0 and len(list(bench.films.glob("*.mp4"))) == 1 and not run.ran.played[0].film
    assert any("No space left" in line for line in run.lines)


@pytest.mark.parametrize("another", [True, False])
async def test_only_its_own_film_is_ended_copied_and_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, another: bool
) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    recordings, played = bench.runtime.recordings, FlowPlayer.run

    async def meanwhile(self: FlowPlayer, *given: Any, **more: Any) -> Any:
        result = await played(self, *given, **more)
        # A person ends the film, and begins one of their own.
        await recordings.stop(bench.instance)
        if another:
            config = bench.runtime.config.get(scope())
            options = RecordingOptions.from_config(config, format="mp4", label="mine")
            control = bench.runtime.manager.control(bench.instance)
            await recordings.start(bench.instance, config, control, by="a person", options=options)
        return result

    monkeypatch.setattr(FlowPlayer, "run", meanwhile)
    run = await bench.run(film=True)
    assert run.exit_code == 0 and not run.ran.played[0].film and "somebody ended it" in run.ran.played[0].notes[0]
    assert not (bench.results / "films").exists() and len(list(bench.films.glob("*add-a*.mp4"))) == 1
    assert (bench.instance.recording is not None) is another


async def test_a_picture_that_could_not_be_saved_is_said_and_not_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", WRONG)
    write = writing.write_atomic

    def full(path: Path, data: bytes, **more: Any) -> None:
        if path.suffix == ".jpg":
            raise OSError(28, "No space left on device")
        write(path, data, **more)

    monkeypatch.setattr(writing, "write_atomic", full)
    run = await bench.run()
    [one] = bench.result()["played"]
    assert one["tries"][0]["picture"] is None and one["notes"] == [
        "its picture could not be saved: No space left on device"
    ]
    assert f"note: {one['notes'][0]}" in run.lines and run.exit_code == 1


async def test_a_link_among_the_files_is_said_to_be_left_out(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    (bench.folder / "b.yaml").symlink_to(bench.write("../shared/b.yaml", WRONG))
    run = await bench.run()
    assert run.exit_code == 0 and run.lines[0] == "b.yaml is a link, and is left out"
    assert bench.result()["linked"] == ["b.yaml"]


async def test_without_a_film_it_is_played_all_the_same_and_says_why(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    renderer = FakeRenderer(missing="there is no helper here")
    bench.runtime.recordings = Recordings(renderer, folder_for=lambda config: bench.films)
    bench.write("a.yaml", add("a"))
    run = await bench.run(film=True)
    assert run.exit_code == 0 and "there is no film" in run.ran.played[0].notes[0]


async def test_a_device_another_agent_works_on_is_not_taken_unless_it_is_said(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    await bench.run()
    other = Caller(scope(), key="other", title="Another agent")
    bench.runtime.hold(other, bench.instance, steal=False)
    run = await bench.run()
    assert run.exit_code == 3 and "Another agent" in run.ran.why
    assert (await bench.run(steal=True)).exit_code == 0


async def test_the_same_seed_gives_the_same_numbers_and_each_file_its_own(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a", "Note {n}"))
    bench.write("b.yaml", add("b", "Note {n}"))
    first = (await bench.run(seed=7)).ran.played
    typed = [one.result.steps[1].said for one in first]
    assert typed[0] != typed[1]
    assert [one.result.steps[1].said for one in (await bench.run(seed=7)).ran.played] == typed
    by_chance = await bench.run()
    assert bench.result()["seed"] == by_chance.ran.seed


async def test_retry_and_tags_and_rows_and_secrets_are_the_order_s(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a", tag="other"))
    bench.write("b.yaml", WRONG.replace("name: Wrong", "name: Wrong\ntags: [wrong]\nretry: 3"))
    wrong = await bench.run(tags=("wrong",), retry=1)
    assert len(wrong.ran.played) == 1 and len(wrong.ran.played[0].result.tries) == 2
    assert any("tried again" in line for line in wrong.lines)
    two = "rows:\n  - {name: one, title: Milk}\n  - {name: two, title: Tea}\nsteps:"
    rows = add("c", "{title}").replace("steps:", two)
    found = await bench.run(bench.write("rows/c.yaml", rows))
    assert [one.name for one in found.ran.played] == ["Add c · one", "Add c · two"]
    secret = add("s").replace('see: {text: "Milk"}', "see: {button: New note}")
    secret = secret.replace('text: "Milk"', "text: {secret: WORD}")
    path = bench.write("rows/s.yaml", secret)
    unknown = await bench.run(path)
    assert not unknown.ran.faulty, unknown.ran.faulty
    assert unknown.exit_code == 4 and "nobody gave the secret WORD" in unknown.ran.played[0].result.why
    # The fake app does not begin anew when it is started again.
    bench.app.writing = None
    known = await bench.run(path, secrets={"WORD": "swordfish-77"})
    assert known.exit_code == 0, known.lines
    said = "\n".join([*known.lines, (bench.results / "result.json").read_text("utf-8"), repr(known)])
    assert "swordfish" not in said and not known.order.secrets


async def test_results_that_cannot_be_written_are_never_a_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    in_the_way = tmp_path / "file"
    in_the_way.write_text("")
    with pytest.raises(RunRefused, match="cannot be written"):
        await bench.begin(results=in_the_way / "results")

    def full(*_: object, **__: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("sim_mirror.flows.results.write_atomic", full)
    run = await bench.run()
    assert run.ran.exit_code == 0 and run.exit_code == 4 and "No space left" in run.lost
    assert sum("could not be written" in line for line in run.lines) == 1


async def test_a_scope_keeps_its_last_runs_and_deletes_nothing_it_did_not_make(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(running, "KEPT", 2)
    bench = Runs(tmp_path)
    path = bench.write("a.yaml", "name: a\nsteps: [{pres: x}]\n")
    first = await bench.run(path, results=None)
    own = first.folder.parent
    (own / "mine").mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (own / "0000-20200101-000000-w0").symlink_to(outside)
    runs = [await bench.run(path, results=None) for _ in range(3)]
    assert outside.is_dir() and (own / "mine").is_dir() and not first.folder.exists()
    assert runs[-1].folder.is_dir() and len(bench.runtime.walkthroughs.of(scope())) == 2
    with pytest.raises(RunRefused, match="no run"):
        bench.runtime.walkthroughs.get(first.id)
    with pytest.raises(RunRefused, match="no run"):
        bench.runtime.walkthroughs.get(runs[-1].id, scope("other"))
    assert bench.runtime.walkthroughs.get(runs[-1].id, scope()) is runs[-1]


async def test_the_newest_results_stay_when_the_clock_is_set_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(running, "KEPT", 3)
    bench = Runs(tmp_path)
    path = bench.write("a.yaml", "name: a\nsteps: [{pres: x}]\n")
    now = [datetime(2031, 6, 1, tzinfo=timezone.utc)]
    runs, folders = running.FlowRuns(bench.runtime, wall=lambda: now[0]), []
    for _ in range(5):
        folders.append((await runs.start(WHO, FlowOrder(path))).folder)
        now[0] -= timedelta(days=400)
    assert [folder.exists() for folder in folders] == [False, False, True, True, True]
    assert [folder.name[:4] for folder in folders] == ["0001", "0002", "0003", "0004", "0005"]


async def test_two_runs_begun_in_one_second_have_a_folder_each(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    path = bench.write("a.yaml", "name: a\nsteps: [{pres: x}]\n")
    monkey = running.FlowRuns(bench.runtime)
    one, two = await bench.run(path, results=None), await monkey.start(WHO, FlowOrder(path))
    assert one.id == two.id and one.folder != two.folder


def test_the_lines_kept_are_the_newest(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(running, "LINES_MAX", 2)
    run = FlowRun("w1", scope(), WHO, FlowOrder(tmp_path), running.Ran("a", "now"), tmp_path)
    for word in "abc":
        run.say(word)
    assert run.since(0) == (["b", "c"], 3) and run.since(2) == (["c"], 3) and run.since(3) == ([], 3)


@pytest.mark.parametrize("kind", ["simulator", "physical", "android", "mac"])
async def test_a_device_goes_by_the_words_a_file_may_use(tmp_path: Path, kind: str) -> None:
    bench = Runs(tmp_path, kind)
    await bench.play(FILE)
    expected = {
        "simulator": {"ios", "iphone", "phone", "simulator"},
        "physical": {"ios", "iphone", "phone", "device"},
        "android": {"android", "phone", "emulator"},
        "mac": {"mac"},
    }
    assert set(places_of(bench.instance)) == expected[kind]


async def test_what_is_seen_in_a_part_is_counted_too(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    part = "parts:\n  look:\n    steps:\n      - see: [New note, {button: New note}]\n"
    text = add("a").replace("steps:\n", f"{part}steps:\n  - use: look\n")
    run = await bench.run(bench.write("a.yaml", text))
    assert run.exit_code == 0 and run.ran.played[0].checked == 4, run.lines


async def test_two_things_with_one_name_are_told_and_neither_is_pressed(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.app.notes = ["Share", "Share"]
    run = await bench.run(bench.write("a.yaml", f"name: a\napp: {APP}\nsteps: [{{press: Share}}]\n"))
    assert run.exit_code == 1 and "say which one" in run.lines[-1] and not bench.app.presses, run.lines


async def test_a_film_that_cannot_be_ended_or_is_still_made_is_said(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    stop = bench.runtime.recordings.stop

    async def broken(instance: Any, **more: Any) -> Any:
        await stop(instance, **more)
        raise RecordingRefused("the disk is full")

    bench.runtime.recordings.stop = broken  # type: ignore[method-assign]
    assert (await bench.run(film=True)).ran.played[0].notes == ("there is no film: the disk is full",)

    async def rendering(instance: Any, **more: Any) -> Any:
        found = await stop(instance, **more)
        return {**found, "recording": {**found["recording"], "files": []}}

    bench.runtime.recordings.stop = rendering  # type: ignore[method-assign]
    assert "still being made" in (await bench.run(film=True)).ran.played[0].notes[0]


async def test_stopped_while_its_film_begins_nothing_is_done(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    start = bench.runtime.recordings.start
    run: FlowRun

    async def stopping(*asked: Any, **more: Any) -> Any:
        bench.runtime.walkthroughs.stop(run)
        return await start(*asked, **more)

    bench.runtime.recordings.start = stopping  # type: ignore[method-assign]
    run = await bench.begin(film=True)
    await bench.runtime.walkthroughs.wait(run, 20)
    assert run.exit_code == 4 and not bench.app.presses and bench.instance.recording is None


async def test_a_device_that_starts_slowly_is_waited_for_and_not_for_ever(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    asked, ready = [0], running.ready_device

    async def slow(context: Any) -> Any:
        asked[0] += 1
        bench.rig.clock.advance(60)
        if asked[0] < 4:
            raise ToolRefused("still booting", "not_ready")
        return await ready(context)

    monkeypatch.setattr(running, "ready_device", slow)
    assert (await bench.run()).exit_code == 0 and asked[0] == 4
    asked[0] = -100
    never = await bench.run()
    assert never.exit_code == 3 and never.ran.why == "still booting"


async def test_agents_switched_off_for_the_project_play_nothing(tmp_path: Path) -> None:
    bench = Runs(tmp_path)
    bench.write("a.yaml", add("a"))
    bench.rig.config.set(agent_tools=False)
    assert (await bench.run()).exit_code == 3
