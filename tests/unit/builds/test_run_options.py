# SPDX-License-Identifier: Apache-2.0
"""What a test run is asked for beside its tests: what xcodebuild is told, and what is said of what came back."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from tests.unit.builds.test_xcodebuild import SCOPE, Rig

from sim_mirror.build import coverage as measured
from sim_mirror.build import xcodebuild
from sim_mirror.build.run_options import RunOptions, reports, run_options
from sim_mirror.build.runner import BuildRefused
from sim_mirror.build.xcresult import SuiteSummary, render_tests, suite_summary
from sim_mirror.testing.fakes import PHONE_UDID, fixture
from sim_mirror.testing.rig import scope
from sim_mirror.tools.answers import build_fields


def report(**ran: int) -> str:
    """What `xccov view --report --only-targets --json` answers, a hundred lines to each target. Its keys are the ones
    Apple's tool is documented to give; no run of it was recorded for these tests."""
    return json.dumps(
        [
            {"name": name.replace("_", "."), "executableLines": 100, "coveredLines": lines, "lineCoverage": lines / 100}
            for name, lines in ran.items()
        ]
    )


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    rig = Rig(tmp_path)
    rig.xcrun.on("xcodebuild", "-showTestPlans", out=fixture("xcodebuild-test-plans.json"))
    return rig


async def answer(rig: Rig, options: RunOptions, log: str = "", **more: Any) -> tuple[Any, list[str]]:
    """A test run asked for `options` that ended, and the lines of its answer."""
    build = await rig.begin("test", options=options, **more)
    if log:
        build.log.write_text(log, encoding="utf-8")
    rig.processes[-1].finish(0)
    said = await rig.runner.result(more.get("scope", SCOPE).id, build.id, wait_s=5)
    return build, said.splitlines()


@pytest.mark.parametrize(
    ("asked", "told"),
    [
        ({}, ()),
        ({"coverage": True}, ("-enableCodeCoverage", "YES")),
        ({"checker": "memory"}, ("-enableAddressSanitizer", "YES")),
        ({"checker": "threads"}, ("-enableThreadSanitizer", "YES")),
        ({"until_failure": 50}, ("-run-tests-until-failure", "-test-iterations", "50")),
        ({"language": "zh-Hans", "region": "TW"}, ("-testLanguage", "zh-Hans", "-testRegion", "TW")),
    ],
)
async def test_each_thing_asked_for_is_what_xcodebuild_is_told_and_nothing_else(
    rig: Rig, asked: dict[str, Any], told: tuple[str, ...]
) -> None:
    await rig.begin("test")
    plain = rig.started[-1][0]
    rig.processes[-1].finish(0)
    await rig.runner.result(SCOPE.id, "b1", wait_s=5)
    await rig.begin("test", options=run_options(asked))
    argv = rig.started[-1][0]
    at = argv.index("never") + 1
    assert argv[at : at + len(told)] == told
    assert len(argv) == len(plain) + len(told) and argv[-1] == "test"


@pytest.mark.parametrize(
    ("asked", "why"),
    [
        ({"coverage": "yes"}, "coverage is true or false"),
        ({"checker": "speed"}, "checker is one of memory, threads"),
        ({"checker": ["memory"]}, "checker is one of memory, threads"),
        ({"until_failure": 1}, "until_failure is a whole number from 2 to 100"),
        ({"until_failure": 101}, "until_failure is a whole number from 2 to 100"),
        ({"until_failure": True}, "until_failure is a whole number"),
        ({"until_failure": "9"}, "until_failure is a whole number"),
        ({"language": "-scheme"}, "language is a language code"),
        ({"language": "de\n"}, "language is a language code"),
        ({"language": 7}, "language is a language code"),
        ({"region": "de"}, "region is a region code of two capital letters"),
        ({"region": 49}, "region is a region code of two capital letters"),
    ],
)
def test_what_is_no_such_thing_is_refused_before_it_can_reach_a_command(asked: dict[str, Any], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        run_options(asked)


async def test_what_cannot_be_is_refused_before_anything_starts(rig: Rig) -> None:
    with pytest.raises(BuildRefused, match="coverage, language: only a test run can be asked for that, not a build"):
        await rig.begin("build", options=RunOptions(coverage=True, language="de"))
    with pytest.raises(BuildRefused, match="until_failure runs a test until it fails and retries until it passes"):
        await rig.begin("test", options=RunOptions(until_failure=5), retries=1)
    with pytest.raises(BuildRefused, match="the thread checker runs on a simulator or a Mac, not on a real device"):
        await rig.begin("test", options=RunOptions(checker="threads"), udid=PHONE_UDID)
    assert rig.started == []


# -- coverage --------------------------------------------------------------------------------------------------------


async def test_a_run_says_how_much_code_ran_and_the_next_of_the_same_tests_how_that_changed(rig: Rig) -> None:
    rig.xcrun.on("xccov", "view", out=report(Kit_framework=70, Notes_app=40, NotesTests_xctest=99))
    build, said = await answer(rig, RunOptions(coverage=True))
    assert rig.xcrun.argv()[-1] == ("xccov", "view", "--report", "--only-targets", "--json", str(build.bundle))
    assert said[1:-1][-3:] == [
        "coverage 55.0% · 110 of 200 lines ran",
        "covered Kit.framework 70.0%",
        "covered Notes.app 40.0%",
    ]
    # Another run of the same tests, by a SimMirror started since: the numbers are kept beside the bundle.
    again = Rig(rig.folder.parent / "again")
    again.folder, again.state = rig.folder, rig.state
    again.runner._state = rig.state
    again.runner._ids = iter([7])  # type: ignore[assignment]
    again.xcrun.on("xccov", "view", out=report(Kit_framework=70, Notes_app=52, New_app=10))
    build, said = await answer(again, RunOptions(coverage=True))
    assert said[1:-1][-4:] == [
        "coverage 44.0%, -11.0 points · 132 of 300 lines ran",
        "covered Kit.framework 70.0%, as before",
        "covered New.app 10.0%",
        "covered Notes.app 52.0%, +12.0 points",
    ]
    tests = build_fields(build)["tests"]
    assert (tests["coverage"]["ran"], tests["coverage"]["was"], tests["checked"]) == (132, 0.55, None)
    assert tests["coverage"]["targets"][1] == {"name": "New.app", "lines": 100, "ran": 10, "share": 0.1, "was": None}


async def test_a_run_of_other_tests_or_another_agents_is_not_compared_with(rig: Rig) -> None:
    rig.xcrun.on("xccov", "view", out=report(Notes_app=40))
    await answer(rig, RunOptions(coverage=True))
    _, said = await answer(rig, RunOptions(coverage=True), only_testing=["NotesProbeTests"])
    assert "coverage 40.0% · 40 of 100 lines ran" in said
    _, said = await answer(rig, RunOptions(coverage=True), scope=scope("topic-2", "ws"))
    assert "coverage 40.0% · 40 of 100 lines ran" in said


async def test_a_result_that_names_no_code_says_that_nothing_was_measured(rig: Rig) -> None:
    for out in ("", report(NotesTests_xctest=90), '{"targets": [7, {"name": "App", "executableLines": 0}]}'):
        rig.xcrun.on("xccov", "view", out=out)
        build, said = await answer(rig, RunOptions(coverage=True))
        assert "coverage was not measured: the run's result names no code but the tests'" in said
        assert build.found.coverage is None and not list(build.bundle.parent.glob("*.coverage.json"))


async def test_a_run_not_asked_for_it_measures_nothing(rig: Rig) -> None:
    build, said = await answer(rig, RunOptions())
    assert not [args for args in rig.xcrun.argv() if args[0] == "xccov"]
    assert not [line for line in said if "cover" in line or "checker" in line or "goes" in line]
    assert (build_fields(build)["tests"]["coverage"], build_fields(build)["tests"]["checked"]) == (None, None)


def test_what_was_kept_and_cannot_be_read_is_passed_over(tmp_path: Path) -> None:
    now = measured.coverage({"targets": [{"name": "App.app", "executableLines": 10, "coveredLines": 12}]})
    assert now is not None and now.total.share == 1.0
    assert measured.compared(now, None) is now
    run = {"scheme": "App"}
    measured.keep(now, tmp_path / "1.xcresult", run)
    (tmp_path / "2.coverage.json").write_text("not json")
    (tmp_path / "3.coverage.json").write_text('{"run": {"scheme": "App"}, "targets": [["App"]]}')
    (tmp_path / "4.coverage.json").write_text("[]")
    was = measured.before(tmp_path / "9.xcresult", run)
    assert was is not None and was.targets == now.targets
    assert measured.before(tmp_path / "9.xcresult", {"scheme": "Other"}) is None
    measured.keep(now, tmp_path / "gone" / "1.xcresult", run)
    assert not (tmp_path / "gone").exists()


def test_a_long_list_of_targets_is_cut_and_says_so() -> None:
    entries = [{"name": f"T{n:02}.framework", "executableLines": 10, "coveredLines": 5} for n in range(22)]
    lines = measured.render_coverage(measured.coverage(entries))
    assert (len(lines), lines[-1]) == (22, "… 2 more targets not listed")
    one = measured.render_coverage(measured.coverage(entries[:1]))
    assert one == ["coverage 50.0% · 5 of 10 lines ran"]
    assert measured.Covered("", 0, 0).share == 0.0


# -- the checkers ----------------------------------------------------------------------------------------------------


async def test_what_a_checker_reported_is_said_once_with_where_it_was(rig: Rig) -> None:
    race = "SUMMARY: ThreadSanitizer: data race Counter.swift:12 in Counter.add()\n"
    build, said = await answer(rig, RunOptions(checker="threads"), log=f"Testing\n{race}more\n{race}")
    assert said.count("threads checker: data race Counter.swift:12 in Counter.add()") == 1
    assert build_fields(build)["tests"]["checked"] == ["data race Counter.swift:12 in Counter.add()"]
    many = "".join(f"SUMMARY: AddressSanitizer: heap-use-after-free A.swift:{n} in f\n" for n in range(12))
    _, said = await answer(rig, RunOptions(checker="memory"), log=many)
    assert "memory checker: heap-use-after-free A.swift:9 in f" in said
    assert "… 2 more reports in the log" in said and "memory checker: heap-use-after-free A.swift:10 in f" not in said


async def test_a_checker_with_nothing_to_say_says_where_it_looked(rig: Rig, tmp_path: Path) -> None:
    _, said = await answer(rig, RunOptions(checker="memory"), log="Testing\n")
    assert "memory checker: no report in the log" in said
    assert reports(tmp_path / "no.log") == ()


def test_a_line_an_app_logs_without_end_is_read_only_at_its_start(tmp_path: Path) -> None:
    log, ends = tmp_path / "test.log", "SUMMARY: ThreadSanitizer: "
    long = f"{ends}a{' ' * 3_000_000}b\n{'x' * 5000}{ends}deep in a line\n"
    log.write_text(f"{long}[1:2] {ends} data race A.swift:3 in f  \n{ends}\n")
    began = time.perf_counter()
    assert reports(log) == ("a", "data race A.swift:3 in f")
    assert time.perf_counter() - began < 2, "a line with a long gap once took minutes"


async def test_a_log_is_read_beside_the_event_loop(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    read_in: list[threading.Thread] = []

    def read(log: Path) -> tuple[str, ...]:
        read_in.append(threading.current_thread())
        return reports(log)

    monkeypatch.setattr(xcodebuild, "reports", read)
    await answer(rig, RunOptions(checker="memory"), log="Testing\n")
    assert read_in and read_in[0] is not threading.main_thread()


# -- until it fails --------------------------------------------------------------------------------------------------


async def test_until_it_fails_says_on_which_go_it_did(rig: Rig) -> None:
    """The recorded bundle is of a run with repeats (Xcode 26.6), one test of which failed three times over."""
    rig.xcrun.on("xcresulttool", "get", "test-results", "summary", out=fixture("xcresult-test-summary-retries.json"))
    rig.xcrun.on("xcresulttool", "get", "test-results", "tests", out=fixture("xcresult-test-tests-retries.json"))
    _, said = await answer(rig, RunOptions(until_failure=40))
    assert next(line for line in said if line.startswith("fail ")).endswith("(failed on go 3 of 40)")
    assert not [line for line in said if line.startswith("no test failed")]


async def test_until_it_fails_and_it_did_not_says_so(rig: Rig) -> None:
    passed = json.dumps({"result": "Passed", "passedTests": 1, "totalTestCount": 1})
    rig.xcrun.on("xcresulttool", "get", "test-results", "summary", out=passed)
    rig.xcrun.on("xcresulttool", "get", "test-results", "tests", out="{}")
    build, said = await answer(rig, RunOptions(until_failure=40))
    assert "no test failed in 40 goes" in said
    assert isinstance(build.found, SuiteSummary) and build.state == "succeeded"
    once = suite_summary({"result": "Failed", "failedTests": 1, "testFailures": [{"testName": "a"}]})
    assert render_tests(once, label="App", until_failure=9)[-1] == "fail a (failed on go 1 of 9)"
