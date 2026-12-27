# SPDX-License-Identifier: Apache-2.0
"""Running a scope's builds and test runs, one at a time, whatever builds them.

What builds a run is a `Toolchain`: xcodebuild for a simulator or an iPhone (`xcodebuild.XcodeToolchain`), Gradle for an
Android device (`gradle.GradleToolchain`), chosen by the kind of device the run is for. A toolchain finds the project,
says which run a call asks for (`Toolchain.prepare`), starts it (`Toolchain.launch`) and reads its answer
(`Toolchain.results`); everything around that is the same for each and is here:

**One at a time in a DerivedData folder**: two runs in one DerivedData folder would undo each other's work, so a
scope runs one build or test run at a time in each -- with ``build.derived_data = "scope"``, the default, one for the
scope; with ``"checkout"``, one for each checkout of its project (`derived`), so a git worktree's build runs beside
another's. Nor do two of a scope's runs build for one device at once: the second would install over the first. A run
longer than its timeout is ended with its process group, and so is one cancelled. A call waits up to `wait_s`; a
build still going answers with its id, and a later call with that id picks it up -- so no tool call has to outlive an
MCP client's timeout. The answer and the head of the log name the source built: the folder, and its branch and commit
(`source.py`).

**One at a time on the Mac, when asked**: a run given a lock file -- ``test.lock_file`` for a test run,
``build.lock_file`` for a build -- holds it while its build tool runs, and a run that finds it held by another, in this
process or any other, waits its turn (`queue`): its call answers that it waits, and for whom, until it starts.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import signal
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from sim_mirror.build.queue import Queue, Turn, describe_holder, duration
from sim_mirror.build.run_options import PLAIN, RunOptions
from sim_mirror.build.source import Source, SourceReader, read_source
from sim_mirror.build.xcresult import BuildSummary, SuiteSummary
from sim_mirror.core.codes import Code
from sim_mirror.host_copy import HostCopy
from sim_mirror.platform.process import signal_group as signal_process_group
from sim_mirror.protocol import DeviceKind
from sim_mirror.scope import Scope
from sim_mirror.seams import StateStore

KINDS = ("build", "test")
STOP_GRACE_S = 5.0
TESTS_MAX = 50
TEST_ID_MAX = 300
#: How many finished runs a scope keeps readable by build_id; older ones are let go.
KEEP_FINISHED = 20
#: How many of a scope's runs a refusal for an unknown build_id names.
RECENT_LISTED = 5


class BuildRefused(Exception):
    """A build that will not be started or read, said so the agent knows what to do instead, with a code a script can
    act on (`core.codes`)."""

    def __init__(self, message: str, code: Code = "build_refused") -> None:
        super().__init__(message)
        self.code: Code = code


def _is_test_id(value: object) -> bool:
    """A test as a failure names it: ``ParsingTests/withArguments(value:)`` has a colon, and a target may have spaces.
    Each reaches the build tool inside one argument, so only a line break or a stray space could make it name something
    else."""
    return isinstance(value, str) and 0 < len(value) <= TEST_ID_MAX and value.isprintable() and value == value.strip()


def test_ids(values: object, what: str, example: str) -> list[str]:
    """The tests a call's `only_testing` or `skip_testing` names -- or why not, with `example` of how they are named."""
    if values is None:
        return []
    if not (isinstance(values, list) and len(values) <= TESTS_MAX and all(_is_test_id(value) for value in values)):
        raise BuildRefused(f"{what} is a list of at most {TESTS_MAX} tests as a failure names them: {example}")
    return values


@dataclass(frozen=True)
class Request:
    """What a call asks to be built or tested, as the tool took it: the toolchain says what each part means to it."""

    kind: str
    folder: Path
    udid: str
    developer_dir: str
    timeout_s: float
    configuration: object = None
    scheme: object = None
    project: object = None
    workspace: object = None
    only_testing: object = None
    skip_testing: object = None
    test_plan: object = None
    retries: int = 0
    #: What a test run is asked for beside its tests.
    options: RunOptions = PLAIN
    warnings: bool = False
    test_diagnostics: bool = False
    #: The device a test run was sent to, when it is not the scope's own; "" when it is.
    device: str = ""
    #: The team that signs a build for a real iPhone when its project names none.
    team: str = ""
    expected_bundle_id: str = ""
    #: The JDK a Gradle build runs with, as ``android.java_home`` names it; "" to find one.
    java_home: str = ""
    catalyst: bool = False
    #: The DerivedData folder the run builds in -- its checkout's (`derived`); None for the scope's own.
    derived: Path | None = None


@dataclass(frozen=True)
class Project:
    """What a run builds: an Xcode project or workspace, as the flag that names it to xcodebuild -- or a Gradle build,
    by its settings file."""

    flag: str
    path: Path

    @property
    def args(self) -> tuple[str, str]:
        return self.flag, str(self.path)


@dataclass
class Build:
    """One build or test run of a scope's, from the call that started it to the answer it gave."""

    id: str
    scope: Scope
    kind: str
    project: Project
    #: What is built: an Xcode scheme, or a Gradle application module.
    scheme: str
    #: How: an Xcode build configuration, or a Gradle build variant.
    configuration: str
    udid: str
    developer_dir: str
    folder: Path
    #: Where the build's intermediate products go.
    derived: Path
    #: Where the run's results are written: an xcresult bundle, or a folder Gradle's reports are kept in.
    bundle: Path
    log: Path
    started: float
    #: Whether the configuration is the one the scheme's own action builds with, as no call or setting named one.
    configuration_from_scheme: bool = False
    #: The scheme's test plan this run names, or "" when the scheme has none and Xcode uses its own test action.
    test_plan: str = ""
    #: Every scheme (or module) the project has, for a refusal that has to point at another.
    schemes: tuple[str, ...] = ()
    #: Whether the answer lists warnings as well as errors.
    warnings: bool = False
    #: The device a test run was sent to, when it is not the scope's own device; "" when it is.
    device: str = ""
    #: What signs a build for a real device: leave to register it and make its profile, and a team when the project
    #: names none.
    catalyst: bool = False
    signing: tuple[str, ...] = ()
    #: What the build tool's environment adds: for Gradle, its JDK, the SDK and the device the tests run on.
    env: dict[str, str] = field(default_factory=dict)
    #: How many times a test run's failed tests are run again.
    retries: int = 0
    #: What a test run was asked for beside its tests.
    options: RunOptions = PLAIN
    #: The tests the run is limited to, and those it leaves out, as the call named them.
    only: tuple[str, ...] = ()
    skip: tuple[str, ...] = ()
    #: Which source this run built -- its folder, branch and commit -- as the run started (`source`).
    source: str = ""
    #: The commit that source line names, in full, and whether files differed from it: what a stamp says (`stamp`).
    commit: str | None = None
    dirty: bool = False
    process: Any = None
    state: str = "running"
    answer: str = ""
    #: What its results say, once it ended with some to read: a build's errors, or the tests' counts and failures.
    found: BuildSummary | SuiteSummary | None = None
    #: What the build made to install: an app bundle, or an APK.
    app: Path | None = None
    #: The installed app's id: its bundle id, or its package name.
    bundle_id: str | None = None
    task: asyncio.Task[None] | None = None
    #: What builds it.
    toolchain: Toolchain | None = field(default=None, repr=False)
    #: Installation and launch are separate from successful compilation.
    installed: bool = False
    launched: bool = False
    #: Why a build that succeeded was not installed or launched; None when it was, or was not to be.
    undelivered: str | None = None
    #: The DerivedData folder the run holds while it runs: one run at a time builds in each.
    lane: Path | None = None
    #: Its place at the lock file it waits its turn at, while it waits or holds it (`queue`); None for none.
    turn: Turn | None = field(default=None, repr=False)
    #: When it began waiting its turn, on the runner's clock; None when it started at once.
    queued_at: float | None = None
    #: How long it waited its turn before it started; None when it started at once.
    waited_s: float | None = None

    @property
    def label(self) -> str:
        """What a person reads at the head of the answer. The plan is named only when there is one to name, so the
        usual line is no longer for having the feature."""
        plan = f" · {self.test_plan}" if self.test_plan else ""
        device = f" · on {self.device}" if self.device else ""
        whose = ", its scheme's" if self.configuration_from_scheme else ""
        return f"{self.scheme} ({self.configuration}{whose}){plan}{device}"


#: Run after a build that succeeded, with the build; answers with the lines to add (install, launch).
After = Callable[[Build], Awaitable[list[str]]]


@dataclass(frozen=True)
class Place:
    """Where a run is kept: its id, when it started, and the results path and log it writes, side by side."""

    build_id: str
    base: Path
    started: float


class Toolchain(Protocol):
    """What builds a run for one kind of device."""

    #: How the answer names what builds: ``xcodebuild``, ``Gradle``.
    name: str

    async def prepare(self, scope: Scope, request: Request, place: Place, state: StateStore) -> Build:
        """The run a call asks for, before anything is started -- or `BuildRefused` saying why it is not one."""
        ...

    async def launch(self, build: Build, request: Request) -> Any:
        """Start the run in its own process group, its output appended to its log: a process with ``pid``,
        ``returncode`` and ``wait()``. Raises `OSError` when it cannot be started."""
        ...

    async def results(self, build: Build) -> list[str]:
        """What a run that ended says, read from what it wrote; sets the build's state, and a build's app."""
        ...

    async def stamped(self, build: Build) -> tuple[Path, str]:
        """The app to install for a build that succeeded, with the commit it was built from in it where it can be,
        and the line its answer says that with."""
        ...


def _closing(build: Build) -> list[str]:
    """The lines every finished run's answer ends with: how long it waited its turn, if it did, the source it built,
    and where its log is."""
    waited = (
        [f"waited {duration(build.waited_s)} for its turn ({build.turn.queue.setting})"]
        if build.waited_s is not None and build.turn is not None
        else []
    )
    return [*waited, *([build.source] if build.source else []), f"log {build.log}"]


def _another(build: Build) -> str:
    return "test run" if build.kind == "test" else "build"


def _enter(queue: Queue | None) -> Turn | None:
    """A run's place at its lock file, locked at once when nobody holds it -- or why the file cannot be used."""
    if queue is None:
        return None
    try:
        return queue.enter()
    except OSError as exc:
        raise BuildRefused(
            f"{queue.setting} {queue.path} cannot be used as a lock file: {exc.strerror or exc}; set it to a file this "
            "user may create and lock, or leave it empty"
        ) from exc


def _head_log(build: Build) -> None:
    """Start a run's log with the source it builds, before the build tool appends its own output."""
    if build.source:
        with contextlib.suppress(OSError), open(build.log, "a", encoding="utf-8") as log:
            log.write(f"{build.source}\n")


def _leave(build: Build) -> None:
    """Let go of a run's place at its lock file, if it has one: the next run in the queue may start."""
    if build.turn is not None:
        build.turn.leave()


class Runner:
    """Every scope's builds and test runs, for one process, each built by the toolchain of its device's kind."""

    def __init__(
        self,
        state: StateStore,
        toolchains: Mapping[DeviceKind, Toolchain],
        *,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        signal_group: Callable[[int, int], None] = signal_process_group,
        stop_grace_s: float = STOP_GRACE_S,
        copy: HostCopy | None = None,
        source: SourceReader = read_source,
    ) -> None:
        self._state = state
        self._toolchains = dict(toolchains)
        self._source = source
        self._copy = copy or HostCopy()
        self._clock = clock
        self._wall = wall
        self._signal = signal_group
        self._stop_grace_s = stop_grace_s
        self._builds: dict[str, Build] = {}
        #: The runs going, by their scope and the DerivedData folder each holds.
        self._running: dict[tuple[str, Path], Build] = {}
        self._ids = itertools.count(1)
        self._lock = asyncio.Lock()

    def running(self, scope_id: str) -> Build | None:
        """A run of this scope's still going -- the first started -- or None."""
        return next((build for build in self._running.values() if build.scope.id == scope_id), None)

    def derived_data(self, scope: Scope) -> Path:
        """The scope's own DerivedData folder, as its store names it; a checkout's is beside it (`derived`)."""
        return self._state.derived_data(scope)

    def runs(self) -> list[Build]:
        """Every build or test run still going."""
        return list(self._running.values())

    def builds_for(self, device_kind: DeviceKind) -> Toolchain | None:
        """What builds for a kind of device; None when nothing here does."""
        return self._toolchains.get(device_kind)

    def toolchain(self, device_kind: DeviceKind) -> Toolchain:
        """What builds for a kind of device -- or why nothing here does."""
        found = self.builds_for(device_kind)
        if found is None:
            raise BuildRefused(f"nothing here builds for this {device_kind} device")
        return found

    async def start(
        self,
        scope: Scope,
        *,
        kind: str,
        folder: Path,
        udid: str,
        developer_dir: str,
        configuration: object = None,
        timeout_s: float,
        scheme: object = None,
        project: object = None,
        workspace: object = None,
        only_testing: object = None,
        skip_testing: object = None,
        test_plan: object = None,
        retries: int = 0,
        options: RunOptions = PLAIN,
        warnings: bool = False,
        test_diagnostics: bool = False,
        device: str = "",
        team: str = "",
        after: After | None = None,
        expected_bundle_id: str = "",
        device_kind: DeviceKind = "simulator",
        java_home: str = "",
        catalyst: bool = False,
        derived: Path | None = None,
        queue: Queue | None = None,
    ) -> Build:
        """Start a build or a test run for a scope, in the DerivedData folder `derived` -- a checkout's -- or, for None,
        the scope's own. Refuses with a reason; never runs two at once in one folder, or for one device of a scope.

        A run given a `queue` holds its lock file while its build tool runs: one that finds it held is kept, waiting
        its turn, and started once it is -- a call reading it meanwhile is told it waits, and for whom.

        A `configuration` of None is the toolchain's own choice: for xcodebuild, the one the scheme's own action builds
        this kind of run with, else Debug. A test run with an `expected_bundle_id` is refused, before it starts, when
        its tests run in another app.
        """
        if kind not in KINDS:
            raise BuildRefused(f"a run is one of {', '.join(KINDS)}")
        if test_plan is not None and kind != "test":
            raise BuildRefused("a test plan says which tests to run; name one on a test run, not a build")
        if retries and kind != "test":
            raise BuildRefused("only a test run can be retried; a build either succeeds or it does not")
        if options.asked() and kind != "test":
            raise BuildRefused(f"{', '.join(options.asked())}: only a test run can be asked for that, not a build")
        if options.until_failure and retries:
            raise BuildRefused("until_failure runs a test until it fails and retries until it passes; ask for one")
        if catalyst and device_kind != "mac":
            raise BuildRefused("catalyst is only for a macOS app target")
        toolchain = self.toolchain(device_kind)
        request = Request(
            kind=kind,
            folder=folder,
            udid=udid,
            developer_dir=developer_dir,
            timeout_s=timeout_s,
            configuration=configuration,
            scheme=scheme,
            project=project,
            workspace=workspace,
            only_testing=only_testing,
            skip_testing=skip_testing,
            test_plan=test_plan,
            retries=retries,
            options=options,
            warnings=warnings,
            test_diagnostics=test_diagnostics,
            device=device,
            team=team,
            expected_bundle_id=expected_bundle_id,
            java_home=java_home,
            catalyst=catalyst,
            derived=derived,
        )
        lane = derived if derived is not None else self._state.derived_data(scope)
        async with self._lock:
            current = self._running.get((scope.id, lane))
            if current is not None:
                # Another checkout's build is held up by the one folder they share, which need not be.
                beside = (
                    '; a build of another checkout runs beside it with build.derived_data = "checkout"'
                    if derived is None and current.folder != folder
                    else ""
                )
                raise BuildRefused(
                    f"{current.kind} {current.id} is still running here; wait for it with build_id {current.id}"
                    f"{beside}",
                    "busy",
                )
            same = next((run for run in self.runs() if run.scope.id == scope.id and run.udid == udid), None)
            if same is not None:
                raise BuildRefused(
                    f"{same.kind} {same.id} of {same.folder} is still running on this device; wait for it with "
                    f"build_id {same.id}",
                    "busy",
                )
            build_id = f"b{next(self._ids)}"
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(self._wall()))
            base = self._state.ensure_dir(self._state.builds_dir(scope)) / f"{stamp}-{build_id}"
            build = await toolchain.prepare(scope, request, Place(build_id, base, self._clock()), self._state)
            build.toolchain = toolchain
            built_from = await self.source_of(folder)
            build.source, build.commit, build.dirty = built_from.line, built_from.commit, built_from.dirty
            _head_log(build)
            turn = _enter(queue)
            started = False
            try:
                if turn is None or turn.held:
                    build.process = await toolchain.launch(build, request)
                started = True
            except OSError as exc:
                raise BuildRefused(f"{toolchain.name} could not be started: {exc}. {self._copy.doctor_hint}") from exc
            finally:
                # A run refused -- or cancelled -- before it is watched never keeps its place at the lock file.
                if not started and turn is not None:
                    turn.leave()
            build.turn = turn
            if build.process is None:
                build.queued_at = self._clock()
            self._forget_finished(scope.id)
            build.lane = lane
            self._builds[build_id] = build
            self._running[(scope.id, lane)] = build
            build.task = asyncio.get_running_loop().create_task(
                self._watch(build, toolchain, request, timeout_s, after)
            )
            return build

    def _forget_finished(self, scope_id: str) -> None:
        """Keep a scope's last `KEEP_FINISHED` finished runs readable by id, and let go of the rest."""
        finished = [
            build
            for build in self._builds.values()
            if build.scope.id == scope_id and build.task is not None and build.task.done()
        ]
        if len(finished) > KEEP_FINISHED:
            for build in finished[: len(finished) - KEEP_FINISHED]:
                del self._builds[build.id]

    async def _watch(
        self, build: Build, toolchain: Toolchain, request: Request, timeout_s: float, after: After | None
    ) -> None:
        try:
            if build.process is None and not await self._take_turn(build, toolchain, request):
                return
            try:
                await asyncio.wait_for(build.process.wait(), timeout=timeout_s)
            except (asyncio.TimeoutError, TimeoutError):
                await self._end(build)
                _leave(build)
                build.state = "timed_out"
                build.answer = "\n".join(
                    [
                        f"{build.kind} {build.id} was stopped after {round(timeout_s)}s, the longest a run may take "
                        f"here (build.timeout_minutes, {self._copy.settings})",
                        *_closing(build),
                    ]
                )
                return
            # Its build tool has ended: the next run in the queue starts while this one's answer is read.
            _leave(build)
            lines = await toolchain.results(build)
            if build.state == "succeeded" and build.kind == "build" and after is not None:
                try:
                    lines += await after(build)
                except BuildRefused as exc:
                    build.undelivered = str(exc)
                    lines.append(f"not launched: {exc}")
            build.answer = "\n".join([*lines, *_closing(build)])
        except asyncio.CancelledError:
            turn = build.turn if build.process is None else None
            await self._end(build)
            build.state = "cancelled"
            said = f" while it waited its turn ({turn.queue.setting})" if turn is not None else ""
            build.answer = "\n".join([f"{build.kind} {build.id} was cancelled{said}", *_closing(build)])
            raise
        finally:
            # However it ended -- cancelled while it waited, too -- it never keeps the lock.
            _leave(build)
            assert build.lane is not None, "a run is watched only once it holds its folder"
            self._running.pop((build.scope.id, build.lane), None)

    async def _take_turn(self, build: Build, toolchain: Toolchain, request: Request) -> bool:
        """Wait for a run's turn at its lock file, then start it: whether it started. One whose file cannot be locked
        or whose build tool cannot be started has failed, and says why."""
        turn, queued_at = build.turn, build.queued_at
        assert turn is not None and queued_at is not None, "only a run waiting its turn waits for it"
        try:
            await turn.wait()
        except OSError as exc:
            return self._failed(build, f"{turn.queue.setting} {turn.queue.path} could not be locked: {exc}")
        build.waited_s = self._clock() - queued_at
        try:
            build.process = await toolchain.launch(build, request)
        except OSError as exc:
            return self._failed(build, f"{toolchain.name} could not be started: {exc}. {self._copy.doctor_hint}")
        return True

    @staticmethod
    def _failed(build: Build, why: str) -> bool:
        build.state = "failed"
        build.answer = "\n".join([f"{build.kind} {build.id} did not start: {why}", *_closing(build)])
        return False

    async def source_of(self, folder: Path) -> Source:
        """The source a run in `folder` would build, as git has it now (`source`)."""
        read = await self._source(folder)
        return read if isinstance(read, Source) else Source(read)

    async def stamped(self, build: Build) -> tuple[Path, str]:
        """The app to install for a build that succeeded, stamped by the toolchain that built it (`stamp`)."""
        assert build.app is not None and build.toolchain is not None, "only a build that made an app is installed"
        return await build.toolchain.stamped(build)

    async def _end(self, build: Build) -> None:
        """End a build and everything it started: TERM to its group, then KILL if it does not go."""
        process = build.process
        if process is None or process.returncode is not None:
            return
        self._signal(process.pid, signal.SIGTERM)
        try:
            await asyncio.wait_for(process.wait(), timeout=self._stop_grace_s)
        except (asyncio.TimeoutError, TimeoutError):
            self._signal(process.pid, signal.SIGKILL)

    async def result(self, scope_id: str, build_id: object, wait_s: float) -> str:
        """A scope's build's answer, waiting up to `wait_s` for it -- or how long it has been running.

        Another scope's build is not there to be read: its errors name that scope's files.
        """
        build = self._builds.get(build_id) if isinstance(build_id, str) else None
        if build is None or build.scope.id != scope_id:
            recent = [known.id for known in self._builds.values() if known.scope.id == scope_id][-RECENT_LISTED:]
            there = f"; recent runs here are {', '.join(recent)}" if recent else "; leave build_id out to start a run"
            raise BuildRefused(f"there is no build {build_id!r}{there}", "not_found")
        if build.task is not None and not build.task.done():
            await asyncio.wait({build.task}, timeout=wait_s)
        if build.task is not None and not build.task.done():
            if build.turn is not None and not build.turn.held and build.queued_at is not None:
                holder = describe_holder(build.turn.queue.path, self._wall())
                return (
                    f"{build.kind} {build.id} waiting for another {_another(build)} to finish ({holder}; "
                    f"{build.turn.queue.setting}) · waited {duration(self._clock() - build.queued_at)} · "
                    f"call again with build_id {build.id}"
                )
            return (
                f"{build.kind} {build.id} still running ({round(self._clock() - build.started)}s) · "
                f"call again with build_id {build.id}"
            )
        return build.answer

    def known(self, build_id: str) -> Build:
        """A run `report` has answered for, whose scope was checked then."""
        return self._builds[build_id]

    async def report(self, scope_id: str, build_id: object, wait_s: float) -> tuple[str, dict[str, Any]]:
        """The existing text result plus explicit stages; result() checks scope ownership before data is read."""
        answer = await self.result(scope_id, build_id, wait_s)
        assert isinstance(build_id, str)
        build = self._builds[build_id]
        running = build.task is not None and not build.task.done()
        return answer, {
            "build_id": build.id,
            "state": "running" if running else build.state,
            "queued": running and build.turn is not None and not build.turn.held,
            "kind": build.kind,
            "installed": build.installed,
            "launched": build.launched,
            "folder": str(build.folder),
            "commit": build.commit,
            "dirty": build.dirty,
        }

    async def cancel(self, scope_id: str) -> bool:
        """End every run a scope has going -- one for each DerivedData folder it builds in. Answers whether it had
        any."""
        builds = [build for build in self.runs() if build.scope.id == scope_id]
        for build in builds:
            await self._cancel(build)
        return bool(builds)

    async def _cancel(self, build: Build) -> None:
        assert build.task is not None, "a run going has the task watching it"
        build.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await build.task

    async def cancel_group(self, group: str) -> int:
        """End every run a group of scopes has going -- its simulator was switched off. Answers how many."""
        builds = [build for build in self.runs() if build.scope.group == group]
        for build in builds:
            await self._cancel(build)
        return len(builds)

    async def shutdown(self) -> None:
        for build in self.runs():
            await self._cancel(build)
