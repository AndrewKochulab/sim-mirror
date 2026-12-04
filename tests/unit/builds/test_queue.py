# SPDX-License-Identifier: Apache-2.0
"""The queue for heavy runs across the Mac: a flock(2) on a lock file other tools share, the holder's note beside it,
and a run that waits its turn, says for whom, stops waiting when cancelled and never keeps the lock."""

from __future__ import annotations

import asyncio
import contextlib
import errno
import fcntl
import json
import os
import signal
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from sim_mirror.build import queue as queue_module
from sim_mirror.build.queue import Holder, Queue, describe_holder, duration, holder_path, read_holder
from sim_mirror.build.runner import Build, BuildRefused, Place, Project, Request, Runner
from sim_mirror.scope import Scope
from sim_mirror.seams import StateStore
from sim_mirror.testing.fakes import BOOTED_UDID, FakeProcess, ManualClock, MemoryStateStore
from sim_mirror.testing.rig import scope

SCOPE = scope("topic-1", "ws")
#: 2026-12-04T10:00:00Z, and two minutes ten seconds after it.
SINCE, NOW = 1796378400.0, 1796378530.0


@contextlib.contextmanager
def held_elsewhere(lock: Path, note: dict[str, Any] | str | None = None) -> Iterator[int]:
    """The lock file held by another holder -- a descriptor of its own, which flock(2) sets apart from every other one
    even in this process, as lockf would not -- with its note beside it."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    if note is not None:
        holder_path(lock).write_text(note if isinstance(note, str) else json.dumps(note))
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def free(lock: Path) -> bool:
    """Whether another holder could take the lock now."""
    descriptor = os.open(lock, os.O_RDWR)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    finally:
        os.close(descriptor)
    return True


# -- the holder's note -----------------------------------------------------------------------------------------------


def test_spans_of_time_read_as_a_person_says_them() -> None:
    assert [duration(s) for s in (-3, 0, 45.4, 130, 3599, 3900)] == ["0s", "0s", "45s", "2m10s", "59m59s", "1h05m"]


def test_a_note_says_who_holds_the_lock_since_when_and_whether_that_process_still_runs(tmp_path: Path) -> None:
    lock = tmp_path / "test.lock"
    note = {"pid": 4242, "tool": "ci-runner", "label": "nightly", "since": "2026-12-04T10:00:00Z"}
    holder_path(lock).write_text(json.dumps(note))
    holder = read_holder(lock, alive=lambda pid: True)
    assert holder == Holder(4242, "ci-runner", "nightly", SINCE, stale=False)
    assert holder.describe(NOW) == "holder: ci-runner pid 4242 · nightly, 2m10s"
    gone = read_holder(lock, alive=lambda pid: False)
    assert gone is not None and gone.describe(NOW) == (
        "holder: ci-runner pid 4242 · nightly, 2m10s -- stale: that process has ended, and whoever holds the lock now "
        "left no note"
    )
    assert describe_holder(lock, NOW, alive=lambda pid: True) == "holder: ci-runner pid 4242 · nightly, 2m10s"


@pytest.mark.parametrize(
    ("note", "said"),
    [
        ({"pid": 7, "since": "2026-12-04T10:00:00"}, "holder: a process pid 7, 2m10s"),
        ({"pid": 7, "since": "2026-12-04T12:00:00+02:00"}, "holder: a process pid 7, 2m10s"),
        ({"tool": "xcodebuild-queue"}, "holder: xcodebuild-queue"),
        ({"pid": True, "label": "x\ny\x00z", "since": 1796378400}, "holder: a process · x yz"),
        ({"pid": -1, "tool": "t" * 200, "since": "yesterday"}, "holder: " + "t" * 79 + "…"),
    ],
)
def test_a_note_says_what_it_can_and_leaves_out_what_it_cannot(tmp_path: Path, note: object, said: str) -> None:
    lock = tmp_path / "test.lock"
    holder_path(lock).write_text(json.dumps(note))
    assert describe_holder(lock, NOW, alive=lambda pid: True) == said


@pytest.mark.parametrize("note", [None, "not json", "[1, 2]", '{"pid": "4242"}', '{"tool": 3}', "\xff\xfe", "{"])
def test_a_missing_or_unreadable_note_leaves_the_holder_unknown(tmp_path: Path, note: str | None) -> None:
    lock = tmp_path / "test.lock"
    if note is not None:
        holder_path(lock).write_text(note, encoding="latin-1")
    assert read_holder(lock) is None
    assert describe_holder(lock, NOW) == "holder unknown: it left no note"


def test_a_note_naming_this_process_is_not_stale(tmp_path: Path) -> None:
    lock = tmp_path / "test.lock"
    holder_path(lock).write_text(json.dumps({"pid": os.getpid()}))
    holder = read_holder(lock)
    assert holder is not None and not holder.stale


# -- taking turns ----------------------------------------------------------------------------------------------------


async def test_a_free_lock_file_is_made_taken_and_noted_then_let_go_and_kept(tmp_path: Path) -> None:
    lock = tmp_path / "queues" / "deep" / "test.lock"
    turn = Queue(lock, "test.lock_file", "project-1a2b/lane-a").enter(pid=4242, wall=lambda: SINCE)
    assert turn.held and lock.is_file() and not free(lock)
    assert json.loads(holder_path(lock).read_text()) == {
        "pid": 4242,
        "tool": "sim-mirror",
        "label": "project-1a2b/lane-a",
        "since": "2026-12-04T10:00:00Z",
    }
    assert turn.take() is True, "taken once, held"
    await turn.wait()
    turn.leave()
    assert free(lock) and lock.is_file() and not holder_path(lock).exists(), "the file stays, the note goes"
    turn.leave()
    assert turn.take() is False and not turn.held, "a turn left is not taken again"


async def test_a_turn_behind_another_holder_waits_until_it_lets_go(tmp_path: Path) -> None:
    lock = tmp_path / "test.lock"
    note = {"pid": 1, "tool": "ci-runner", "label": "nightly", "since": "2026-12-04T10:00:00Z"}
    with held_elsewhere(lock, note) as other:
        turn = Queue(lock, "test.lock_file", "project", poll_s=0.01).enter()
        assert not turn.held and turn.take() is False
        waiting = asyncio.ensure_future(turn.wait())
        await asyncio.sleep(0.05)
        assert not waiting.done() and json.loads(holder_path(lock).read_text()) == note, "its note is left alone"
        fcntl.flock(other, fcntl.LOCK_UN)
        await asyncio.wait_for(waiting, 5)
    assert turn.held and json.loads(holder_path(lock).read_text())["pid"] == os.getpid()
    turn.leave()
    assert free(lock)


async def test_a_turn_cancelled_while_it_waits_stops_and_never_takes_the_lock(tmp_path: Path) -> None:
    lock = tmp_path / "test.lock"
    with held_elsewhere(lock) as other:
        turn = Queue(lock, "test.lock_file", "project", poll_s=0.01).enter()
        waiting = asyncio.ensure_future(turn.wait())
        await asyncio.sleep(0.02)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        turn.leave()
        fcntl.flock(other, fcntl.LOCK_UN)
        assert free(lock) and not turn.held


def test_leaving_keeps_a_note_that_is_no_longer_its_own_and_a_note_that_cannot_be_written_keeps_the_turn(
    tmp_path: Path,
) -> None:
    lock = tmp_path / "test.lock"
    turn = Queue(lock, "test.lock_file", "project").enter()
    holder_path(lock).write_text('{"pid": 1, "tool": "someone else"}')
    turn.leave()
    assert holder_path(lock).read_text() == '{"pid": 1, "tool": "someone else"}'
    holder_path(lock).unlink()
    holder_path(lock).mkdir()
    unnoted = Queue(lock, "test.lock_file", "project").enter()
    assert unnoted.held and not free(lock)
    unnoted.leave()
    assert free(lock)


def test_a_file_that_cannot_be_opened_or_locked_says_so_and_is_left_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a-file").write_text("")
    with pytest.raises(OSError):
        Queue(tmp_path / "a-file" / "test.lock", "test.lock_file", "project").enter()
    closed: list[int] = []
    real_close = os.close

    def close(descriptor: int) -> None:
        closed.append(descriptor)
        real_close(descriptor)

    def refuse(descriptor: int, operation: int) -> None:
        raise OSError(errno.ENOLCK, "No locks available")

    monkeypatch.setattr(os, "close", close)
    monkeypatch.setattr(fcntl, "flock", refuse)
    with pytest.raises(OSError, match="No locks available"):
        Queue(tmp_path / "test.lock", "test.lock_file", "project").enter()
    assert len(closed) == 1


# -- a run waiting its turn ------------------------------------------------------------------------------------------


class Toolchain:
    """A build tool that runs until a test ends it."""

    name = "fakebuild"

    def __init__(self) -> None:
        self.processes: list[FakeProcess] = []
        self.launch_error: OSError | None = None

    async def prepare(self, scope: Scope, request: Request, place: Place, state: StateStore) -> Build:
        return Build(
            id=place.build_id,
            scope=scope,
            kind=request.kind,
            project=Project("-project", request.folder / "App.xcodeproj"),
            scheme="App",
            configuration="Debug",
            udid=request.udid,
            developer_dir=request.developer_dir,
            folder=request.folder,
            derived=state.derived_data(scope),
            bundle=place.base.with_suffix(".xcresult"),
            log=place.base.with_suffix(".log"),
            started=place.started,
        )

    async def launch(self, build: Build, request: Request) -> FakeProcess:
        if self.launch_error is not None:
            raise self.launch_error
        process = FakeProcess(7000 + len(self.processes))
        self.processes.append(process)
        return process

    async def results(self, build: Build) -> list[str]:
        build.state = "succeeded"
        return [f"{build.kind} ok"]

    async def stamped(self, build: Build) -> tuple[Path, str]:
        raise AssertionError("nothing here is installed")


class Rig:
    def __init__(self, tmp_path: Path) -> None:
        self.lock = tmp_path / "queue" / "test.lock"
        self.toolchain = Toolchain()
        self.signals: list[tuple[int, int]] = []
        self.clock = ManualClock()
        self.runner = Runner(
            MemoryStateStore(tmp_path),
            {"simulator": self.toolchain},
            clock=self.clock,
            wall=lambda: NOW,
            signal_group=self.signal,
            stop_grace_s=0.01,
            source=self.source,
        )
        self.folder = tmp_path / "App"

    async def source(self, folder: Path) -> str:
        return ""

    def signal(self, pid: int, sig: int) -> None:
        self.signals.append((pid, sig))
        next(process for process in self.toolchain.processes if process.pid == pid).finish(-sig)

    def queue(self, setting: str = "test.lock_file") -> Queue:
        return Queue(self.lock, setting, "topic-1/lane-a", poll_s=0.01)

    async def begin(self, kind: str = "test", **options: Any) -> Build:
        return await self.runner.start(
            SCOPE,
            kind=kind,
            folder=self.folder,
            udid=BOOTED_UDID,
            developer_dir="",
            timeout_s=options.pop("timeout_s", 60),
            queue=options.pop("queue", self.queue()),
            **options,
        )


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


async def test_a_run_holds_a_free_lock_file_while_its_tool_runs_and_lets_go_as_it_ends(rig: Rig) -> None:
    build = await rig.begin()
    assert len(rig.toolchain.processes) == 1, "started at once"
    assert not free(rig.lock) and json.loads(holder_path(rig.lock).read_text())["label"] == "topic-1/lane-a"
    rig.toolchain.processes[0].finish(0)
    answer = await rig.runner.result(SCOPE.id, build.id, wait_s=5)
    assert answer == f"test ok\nlog {build.log}", "nothing said of a queue it did not wait in"
    assert free(rig.lock) and not holder_path(rig.lock).exists()


async def test_a_run_behind_another_holder_waits_says_for_whom_and_starts_once_it_lets_go(rig: Rig) -> None:
    note = {"pid": os.getpid(), "tool": "ci-runner", "label": "nightly", "since": "2026-12-04T10:00:00Z"}
    with held_elsewhere(rig.lock, note) as other:
        build = await rig.begin()
        assert rig.toolchain.processes == [], "not started while another holds the file"
        rig.clock.advance(45)
        answer, data = await rig.runner.report(SCOPE.id, build.id, wait_s=0)
        assert answer == (
            "test b1 waiting for another test run to finish (holder: ci-runner pid "
            f"{os.getpid()} · nightly, 2m10s; test.lock_file) · waited 45s · call again with build_id b1"
        )
        assert data["state"] == "running" and data["queued"] is True
        with pytest.raises(BuildRefused, match="test b1 is still running here"):
            await rig.begin()
        fcntl.flock(other, fcntl.LOCK_UN)
        for _ in range(500):
            if rig.toolchain.processes:
                break
            await asyncio.sleep(0.01)
    assert len(rig.toolchain.processes) == 1 and not free(rig.lock)
    _, data = await rig.runner.report(SCOPE.id, build.id, wait_s=0)
    assert data["queued"] is False
    assert (await rig.runner.result(SCOPE.id, build.id, wait_s=0)).startswith("test b1 still running")
    rig.toolchain.processes[0].finish(0)
    answer = await rig.runner.result(SCOPE.id, build.id, wait_s=5)
    assert answer == f"test ok\nwaited 45s for its turn (test.lock_file)\nlog {build.log}"
    assert free(rig.lock)


async def test_a_build_waits_for_another_build_and_says_so(rig: Rig) -> None:
    with held_elsewhere(rig.lock):
        build = await rig.begin("build", queue=rig.queue("build.lock_file"))
        answer = await rig.runner.result(SCOPE.id, build.id, wait_s=0)
        assert answer.startswith(
            "build b1 waiting for another build to finish (holder unknown: it left no note; build.lock_file)"
        )
        await rig.runner.shutdown()


async def test_a_run_cancelled_while_it_waits_stops_waiting_and_never_takes_the_lock(rig: Rig) -> None:
    with held_elsewhere(rig.lock) as other:
        build = await rig.begin()
        await asyncio.sleep(0.02)
        assert await rig.runner.cancel(SCOPE.id) is True
        assert build.state == "cancelled" and rig.signals == [] and rig.toolchain.processes == []
        assert await rig.runner.result(SCOPE.id, build.id, wait_s=0) == (
            f"test b1 was cancelled while it waited its turn (test.lock_file)\nlog {build.log}"
        )
        fcntl.flock(other, fcntl.LOCK_UN)
        assert free(rig.lock), "its descriptor was closed: nothing of it waits on the file"
    assert rig.runner.running(SCOPE.id) is None


async def test_a_run_cancelled_or_timed_out_while_it_holds_the_lock_ends_its_tool_first_then_lets_go(
    rig: Rig,
) -> None:
    build = await rig.begin()
    await asyncio.sleep(0)
    assert await rig.runner.cancel(SCOPE.id) is True
    assert rig.signals == [(7000, signal.SIGTERM)] and build.state == "cancelled" and free(rig.lock)
    timed = await rig.begin(timeout_s=0.01)
    assert (await rig.runner.result(SCOPE.id, timed.id, wait_s=5)).startswith("test b2 was stopped after 0s")
    assert timed.state == "timed_out" and free(rig.lock)


async def test_a_lock_file_that_cannot_be_used_refuses_the_run_before_anything_starts(rig: Rig, tmp_path: Path) -> None:
    (tmp_path / "a-file").write_text("")
    with pytest.raises(BuildRefused) as refused:
        await rig.begin(queue=Queue(tmp_path / "a-file" / "test.lock", "test.lock_file", "topic-1"))
    assert str(refused.value).startswith(f"test.lock_file {tmp_path / 'a-file' / 'test.lock'} cannot be used as a lock")
    assert rig.runner.runs() == [] and rig.toolchain.processes == []


async def test_a_build_tool_that_cannot_start_lets_go_of_the_lock_whether_it_waited_or_not(rig: Rig) -> None:
    rig.toolchain.launch_error = OSError(errno.ENOENT, "No such file or directory")
    with pytest.raises(BuildRefused, match="fakebuild could not be started"):
        await rig.begin()
    assert free(rig.lock) and rig.runner.runs() == []
    with held_elsewhere(rig.lock) as other:
        build = await rig.begin()
        fcntl.flock(other, fcntl.LOCK_UN)
        answer = await rig.runner.result(SCOPE.id, build.id, wait_s=5)
    assert answer.startswith("test b2 did not start: fakebuild could not be started")
    assert "\nwaited 0s for its turn (test.lock_file)\n" in answer
    assert build.state == "failed" and free(rig.lock)


async def test_a_lock_file_that_stops_locking_while_a_run_waits_fails_the_run(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    with held_elsewhere(rig.lock):
        build = await rig.begin()

        def refuse(descriptor: int, operation: int) -> None:
            raise OSError(errno.ENOLCK, "No locks available")

        monkeypatch.setattr(queue_module.fcntl, "flock", refuse)
        answer = await rig.runner.result(SCOPE.id, build.id, wait_s=5)
        monkeypatch.undo()
    assert answer.startswith(f"test b1 did not start: test.lock_file {rig.lock} could not be locked:")
    assert build.state == "failed" and rig.toolchain.processes == []
