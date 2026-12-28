# SPDX-License-Identifier: Apache-2.0
"""The results folder: every exit code, and JUnit that is read back."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ElementTree
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.build.junit import read_results
from sim_mirror.build.junit import summary as read_back
from sim_mirror.flows import results as writing
from sim_mirror.flows.gather import Found
from sim_mirror.flows.model import Fault
from sim_mirror.flows.player import FlowResult, FlowStep, FlowTry
from sim_mirror.flows.results import JUNIT, RESULT, Played, Ran, ResultsFolder, play_line, slug, step_line, summary

STEP = FlowStep("1", 3, "press “Save”", "passed", took_ms=512, box=(1.0, 2.0, 3.0, 4.0))
WRONG = FlowStep("2", 4, "see “Milk”", "failed", "there is no “Milk” within 8 s", "not_seen")
PASSED = FlowTry("passed", (STEP,), took_ms=900)
FAILED = FlowTry("failed", (STEP, WRONG), WRONG.why, "not_seen", 900, b"\xff\xd8jpeg", ("one", "two"))
STOPPED = FlowTry("not_judged", (STEP,), "it was stopped", "stopped")
RESULTS: dict[str, FlowResult] = {
    "passed": FlowResult("passed", (PASSED,)),
    "flaky": FlowResult("flaky", (FAILED, PASSED), WRONG.why, "not_seen"),
    "failed": FlowResult("failed", (FAILED,), WRONG.why, "not_seen"),
    "not_judged": FlowResult("not_judged", (STOPPED,), STOPPED.why, "stopped"),
    "no_device": FlowResult("not_judged", (), "nobody chose a device", "no_device"),
}  # fmt: skip
FAULT = Found("deep/bad.yaml", Path("bad.yaml"), None, (Fault(3, "“pres” is no step"), Fault(9, "x", "part.yaml")))


def ran(*outcomes: str, **more: Any) -> Ran:
    played = tuple(
        Played(number, f"deep/{one}.yaml", f"Add a {one}", RESULTS[one], took_ms=1500, checked=1)
        for number, one in enumerate(outcomes, 1)
    )
    more = {"state": "ended", "total": len(played), **more}
    return Ran("walkthroughs", "2026-12-28T10:00:00+00:00", played=played, **more)


@pytest.mark.parametrize(
    ("of", "code"),
    [
        (ran("passed", "flaky"), 0),
        (ran("passed", "failed", "not_judged"), 1),
        (ran(faulty=(FAULT,)), 2),
        (ran("no_device", "not_judged"), 3),
        (ran("passed", "not_judged"), 4),
        (ran("passed", total=2, why="a person touched the device"), 4),
        (ran(why="there is no walkthrough"), 4),
    ],
)
def test_each_exit_code_and_a_build_server_sees_the_same(tmp_path: Path, of: Ran, code: int) -> None:
    assert of.exit_code == code
    folder = ResultsFolder(tmp_path / "results")
    folder.write(of)
    assert json.loads((folder.folder / RESULT).read_text("utf-8"))["exit_code"] == code
    # Nothing that is not a pass is one there.
    back = read_back([read_results([folder.folder / JUNIT])], None)
    assert back.passed is (code == 0)
    suite = ElementTree.parse(folder.folder / JUNIT).getroot()[0]
    broken = int(suite.get("failures", "")) + int(suite.get("errors", ""))
    assert int(suite.get("tests", "")) == len(suite) and (broken == 0) is (code == 0)


def test_a_run_that_was_killed_leaves_no_file_that_reads_as_a_pass(tmp_path: Path) -> None:
    ResultsFolder(tmp_path).write(ran("passed", state="running", total=2))
    back = read_back([read_results([tmp_path / JUNIT])], None)
    assert not back.passed and back.failures[0].message == "1 of 2 were not played: the run has not ended"


def test_junit_read_back_names_each_and_says_why(tmp_path: Path) -> None:
    folder = ResultsFolder(tmp_path)
    folder.write(ran("passed", "failed", "flaky", "not_judged", faulty=()))
    back = read_back([read_results([tmp_path / JUNIT])], None)
    assert (back.passed_count, back.failed_count) == (2, 2)
    assert [(one.test, one.message) for one in back.failures] == [
        ("deep.failed/Add a failed", WRONG.why),
        ("deep.not_judged/Add a not_judged", "it was stopped"),
    ]
    text = (tmp_path / JUNIT).read_text("utf-8")
    assert "flaky: it passed at try 2" in text and "press “Save”" in text and 'time="1.500"' in text


def test_what_xml_cannot_hold_does_not_break_it(tmp_path: Path) -> None:
    result = FlowResult("failed", (), "a\x00b\x1b[0m <c> & \ud800", "failed")
    of = Ran("a&b", "now", "ended", total=1, played=(Played(1, "é/😀.yaml", 'x"\x07', result),))
    ResultsFolder(tmp_path).write(of)
    assert [one.state for one in read_results([tmp_path / JUNIT])] == ["failed"]
    assert json.loads((tmp_path / RESULT).read_text("utf-8"))["played"][0]["why"].startswith("a\x00b")


def test_pictures_logs_and_the_film_stand_beside_it_and_the_result_says_where(tmp_path: Path) -> None:
    film = tmp_path / "film.mp4"
    film.write_bytes(b"film")
    folder = ResultsFolder(tmp_path / "results")
    (tmp_path / "results" / "mine.txt").write_text("stays")
    kept = folder.keep(ran("failed").played[0], film)
    folder.write(Ran("x", "now", "ended", total=1, played=(kept,)))
    one = json.loads((folder.folder / RESULT).read_text("utf-8"))["played"][0]
    assert one["film"] == "films/001-add-a-failed.mp4" and (folder.folder / one["film"]).read_bytes() == b"film"
    [first] = one["tries"]
    assert (folder.folder / first["picture"]).read_bytes() == FAILED.picture
    assert (folder.folder / first["log"]).read_text() == "one\ntwo\n"
    assert first["steps"][0]["box"] == [1.0, 2.0, 3.0, 4.0] and first["steps"][1]["box"] is None
    assert (folder.folder / "mine.txt").read_text() == "stays"
    # Pictures are not carried along once they are on the disk.
    assert kept.result.tries[0].picture == b"" and kept.result.tries[0].log == ("",)
    passed = folder.keep(ran("passed").played[0])
    assert passed.film == "" and passed.result.tries[0].picture is None


def test_a_film_that_does_not_fit_leaves_no_half_of_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(source: Path, to: str) -> None:
        Path(to).write_bytes(b"ha")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(writing.shutil, "copyfile", full)
    kept = ResultsFolder(tmp_path).keep(ran("passed").played[0], tmp_path / "film.mp4")
    assert not list((tmp_path / "films").iterdir()) and kept.film == ""
    assert kept.notes[-1] == "its film could not be saved: No space left on device. It stays with the recordings"


def test_nothing_is_written_through_a_link_that_stands_in_the_results(tmp_path: Path) -> None:
    film, mine = tmp_path / "film.mp4", tmp_path / "mine"
    film.write_bytes(b"film")
    mine.mkdir()
    (mine / "dear.txt").write_text("stays")
    folder = ResultsFolder(tmp_path / "results")
    one = ran("failed").played[0]
    names = ("films/001-add-a-failed.mp4", "pictures/001-add-a-failed-try-1.jpg", "logs/001-add-a-failed-try-1.log")
    for name in (*names, RESULT, JUNIT):
        (folder.folder / name).parent.mkdir(exist_ok=True)
        (folder.folder / name).symlink_to(mine / "dear.txt")
    folder.write(Ran("x", "now", "ended", total=1, played=(folder.keep(one, film),)))
    # The link is replaced, and what it led to is as it was.
    assert (mine / "dear.txt").read_text() == "stays" and (folder.folder / names[0]).read_bytes() == b"film"
    assert not any((folder.folder / name).is_symlink() for name in (*names, RESULT, JUNIT))


def test_a_linked_folder_in_the_results_is_not_written_into_and_that_is_said(tmp_path: Path) -> None:
    film, mine = tmp_path / "film.mp4", tmp_path / "mine"
    film.write_bytes(b"film")
    mine.mkdir()
    folder = ResultsFolder(tmp_path / "results")
    for name in ("films", "pictures", "logs"):
        (folder.folder / name).symlink_to(mine)
    kept = folder.keep(ran("failed").played[0], film)
    assert not list(mine.iterdir())
    assert [note.split(". ")[0] for note in kept.notes[-3:]] == [
        "its picture could not be saved: pictures is a link",
        "its log could not be saved: logs is a link",
        "its film could not be saved: films is a link",
    ]
    folder.write(Ran("x", "now", "ended", total=1, played=(kept,)))
    found = json.loads((folder.folder / RESULT).read_text("utf-8"))["played"][0]
    # The result names no file that is not there.
    assert (found["film"], found["tries"][0]["picture"], found["tries"][0]["log"]) == (None, None, None)


def test_it_is_said_in_a_few_plain_lines() -> None:
    [passed, flaky, failed, unjudged] = map(play_line, ran("passed", "flaky", "failed", "not_judged").played)
    assert passed == "Passed. 1 step, 1 thing checked"
    assert flaky.startswith("Passed at try 2, so it is flaky.") and failed == f"Failed: {WRONG.why}"
    assert unjudged == "Not judged: it was stopped"
    assert summary(ran("passed", "failed")) == ["2 walkthroughs: 1 passed, 1 failed"]
    assert summary(ran("passed", total=3, why="a person"))[-1] == "a person"
    assert summary(ran(why="there is none")) == ["Nothing was played: there is none"]
    assert summary(ran(faulty=(FAULT,))) == [
        "deep/bad.yaml, line 3: “pres” is no step",
        "part.yaml, line 9: x",
        "Nothing was played: 1 file has a fault",
    ]
    assert step_line(STEP) == "  1  press “Save”              0.5 s"
    assert step_line(WRONG) == "  2  see “Milk”: there is no “Milk” within 8 s"
    assert step_line(FlowStep("3", 1, "press “X”", "skipped", "only on ipad")).endswith("passed over, only on ipad")


def test_a_running_one_has_no_exit_code_yet_and_names_make_file_names(tmp_path: Path) -> None:
    assert writing.fields(ran("passed", state="running", total=2))["exit_code"] is None
    assert [slug("Añadir: Nota!"), slug("買う"), len(slug("x" * 200))] == ["anadir-nota", "walkthrough", 60]
