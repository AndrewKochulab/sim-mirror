# SPDX-License-Identifier: Apache-2.0
"""Runs: a file or a folder of walkthroughs, played one after another on one device, with a results folder.

A run goes on by itself. Who began it gets an id at once, and asks how it stands (`FlowRuns.report`), as with a build.
`sim-mirror run` and the tool `sim_flow` are the same run, so what one says of a file the other says too.

* **Everything is read first** (`flows.gather`). A file with a fault, and nothing is played.
* **The device** is the one named, else the caller's own, else its scope's. It is started when it is switched off: it
  was chosen. With none chosen nothing is made, and the run says which there are.
* **It keeps the device from its first walkthrough to its last,** also while a film between two of them is written.
* **It ends** when it is stopped, when a person touches the device, when there is no device any more, and -- for a
  command at a terminal -- when nobody has asked about it for `WATCH_S`: the terminal was closed.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import logging
import re
import secrets
import shutil
from collections.abc import Callable, Collection, Mapping
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sim_mirror.core.drivers import Held
from sim_mirror.core.instance import DeviceInstance, Driver
from sim_mirror.core.manager import SimulatorUnavailable
from sim_mirror.core.recordings import MAX_SECONDS, RecordingOptions, RecordingRefused, RecordingRun
from sim_mirror.flows.beside import needs_beside
from sim_mirror.flows.device_driver import DeviceDriver
from sim_mirror.flows.driver import FlowTrouble
from sim_mirror.flows.expand import FlowPlay, walkthrough_plays
from sim_mirror.flows.gather import Found, Gathered, gather
from sim_mirror.flows.model import Step, Walkthrough
from sim_mirror.flows.player import Cause, FlowEvent, FlowPlayer, FlowResult, FlowStep, where
from sim_mirror.flows.results import (
    NOT_JUDGED,
    PASSED,
    Played,
    Ran,
    ResultsFolder,
    link_line,
    play_line,
    slug,
    step_line,
)
from sim_mirror.flows.schema import SEEDS
from sim_mirror.platform.errors import DeviceControlError
from sim_mirror.platform.identifiers import PHONE_PREFIX
from sim_mirror.scope import Scope
from sim_mirror.seams import Caller
from sim_mirror.tools.context import ready_device
from sim_mirror.tools.results import ToolRefused

if TYPE_CHECKING:
    from sim_mirror.core.runtime import Runtime

logger = logging.getLogger(__name__)

#: How long a device that was switched off may take until it can be played on.
START_S = 300.0
#: How long a run that is watched goes on with nobody asking about it, and how often that is looked at.
WATCH_S, WATCH_AGAIN_S = 60.0, 5.0
#: How many ended runs a scope keeps, to be asked about and in its results folders.
KEPT = 20
#: How many lines of what happens are kept to be read as it happens, the newest.
LINES_MAX = 5000
#: How wide the narrow side of an Android device is from which it is a tablet, as Android itself says.
TABLET_DP = 600
#: What a run's own folder is called: when it began, and its id.
_FOLDER = re.compile(r"\A(\d{4,})-\d{8}-\d{6}-w\d+(?:-\d+)?\Z")


class RunRefused(Exception):
    """A run that is not begun, or one nobody knows."""


@dataclass(frozen=True)
class FlowOrder:
    """What to play, and how."""

    path: Path
    #: The folder nothing outside of is read.
    within: Path | None = None
    tags: tuple[str, ...] = ()
    #: The device: its UDID, or its whole name when only one has it. Empty for the caller's own.
    device: str = ""
    #: What `{n}` is made from, so that a run can be played again with the same words. None for one by chance.
    seed: int | None = None
    #: How often each file is tried again, in place of what it says itself.
    retry: int | None = None
    #: The folder for its results. None for one of the scope's own, of which the last `KEPT` stay.
    results: Path | None = None
    film: bool = True
    may_stay: bool = False
    #: The kinds of links its files may open on a real device, beside web addresses: ``tel``, ``notes``.
    open_links: Collection[str] = ()
    steal: bool = False
    #: The secrets the files may ask for, by name.
    secrets: Mapping[str, str] = field(default_factory=dict, repr=False)
    #: End it when nobody asks about it any more.
    watched: bool = False


@dataclass
class FlowRun:
    """One run, from the call that began it."""

    id: str
    scope: Scope
    caller: Caller
    order: FlowOrder
    ran: Ran
    folder: Path
    #: What happened, a line each, and how many lines before these were let go.
    lines: list[str] = field(default_factory=list)
    dropped: int = 0
    #: What is being played now.
    now: str = ""
    #: Why its results could not be written; empty while they can.
    lost: str = ""
    stopping: bool = False
    #: It was given secrets to type, so a picture of it may show one.
    had_secrets: bool = False
    player: FlowPlayer | None = field(default=None, repr=False)
    #: What keeps the device between two of its walkthroughs. While one is played its driver does.
    hold: Driver | None = field(default=None, repr=False)
    task: asyncio.Task[None] | None = field(default=None, repr=False)
    asked_at: float = 0.0

    @property
    def over(self) -> bool:
        return self.ran.state != "running"

    def say(self, line: str) -> None:
        self.lines.append(line)
        if len(self.lines) > LINES_MAX:
            gone = len(self.lines) - LINES_MAX
            del self.lines[:gone]
            self.dropped += gone

    def since(self, line: int) -> tuple[list[str], int]:
        """What was said from this line on, and which line comes next."""
        return self.lines[max(0, line - self.dropped) :], self.dropped + len(self.lines)

    @property
    def exit_code(self) -> int:
        """What a command ends with. Results that nobody can read are not a pass."""
        code = self.ran.exit_code
        return NOT_JUDGED if self.lost and code == PASSED else code


class FlowRuns:
    """Every run of a runtime's."""

    def __init__(self, runtime: Runtime, *, wall: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self._runtime = runtime
        self._wall = wall
        self._ids = itertools.count(1)
        self._runs: dict[str, FlowRun] = {}

    # -- asking ------------------------------------------------------------------------------------------------------

    def get(self, run_id: object, scope: Scope | None = None) -> FlowRun:
        """A run by its id, of this scope where one is given."""
        run = self._runs.get(run_id) if isinstance(run_id, str) else None
        if run is None or (scope is not None and run.scope.id != scope.id):
            raise RunRefused(f"there is no run {run_id}: the last {KEPT} are kept while SimMirror runs")
        run.asked_at = self._runtime.clock()
        return run

    def of(self, scope: Scope) -> list[FlowRun]:
        return [run for run in self._runs.values() if run.scope.id == scope.id]

    async def wait(self, run: FlowRun, seconds: float) -> None:
        """Until it has ended, at most so long."""
        if run.task is not None and seconds > 0:
            await asyncio.wait({run.task}, timeout=seconds)
        run.asked_at = self._runtime.clock()

    # -- beginning and ending ----------------------------------------------------------------------------------------

    async def start(self, caller: Caller, order: FlowOrder) -> FlowRun:
        """Read what is asked for, and begin to play it. What cannot be played ends at once, with why."""
        gathered = await asyncio.to_thread(gather, order.path, within=order.within, tags=order.tags)
        run_id = f"w{next(self._ids)}"
        folder = await asyncio.to_thread(self._folder, caller.scope, order, run_id)
        seed = order.seed if order.seed is not None else secrets.randbelow(SEEDS[1] + 1)
        plays = [(found, play) for found in gathered.files if found.walkthrough for play in _plays(found, order)]
        ran = Ran(
            asked=order.path.name or str(order.path),
            started_at=self._wall().isoformat(timespec="seconds"),
            seed=seed,
            total=0 if gathered.faulty else len(plays),
            faulty=gathered.faulty,
            parts=gathered.parts,
            linked=gathered.linked,
            why=gathered.why,
        )
        run = FlowRun(run_id, caller.scope, caller, order, ran, folder, asked_at=self._runtime.clock())
        run.had_secrets = bool(order.secrets)
        for name in gathered.linked:
            run.say(link_line(name))
        self._forget(caller.scope)
        self._runs[run_id] = run
        if not ran.total:
            run.ran = replace(ran, state="ended")
            await self._write(run)
            return run
        await self._write(run)
        run.task = asyncio.get_running_loop().create_task(self._run(run, gathered, plays))
        return run

    def stop(self, run: FlowRun) -> None:
        """End it before the next thing is done. What the device had is put back."""
        run.stopping = True
        if run.player is not None:
            run.player.stop()

    async def shutdown(self) -> None:
        """End every run now: the device is given back what it had."""
        going = [run.task for run in self._runs.values() if run.task is not None and not run.task.done()]
        for task in going:
            task.cancel()
        await asyncio.gather(*going, return_exceptions=True)

    # -- its folder --------------------------------------------------------------------------------------------------

    def _own(self, scope: Scope) -> Path:
        state = self._runtime.state
        return state.ensure_dir(state.ensure_dir(state.builds_dir(scope)) / "walkthroughs")

    def _folder(self, scope: Scope, order: FlowOrder, run_id: str) -> Path:
        try:
            if order.results is not None:
                return ResultsFolder(order.results).folder
            own = self._own(scope)
            named = f"{self._prune(scope, own):04d}-{self._wall().astimezone().strftime('%Y%m%d-%H%M%S')}-{run_id}"
            for folder in (own / named, *(own / f"{named}-{again}" for again in range(2, 100))):
                with suppress(FileExistsError):
                    folder.mkdir(mode=0o700)
                    return folder
        except OSError as exc:
            raise RunRefused(f"its results cannot be written: {exc}") from exc
        raise RunRefused("its results cannot be written: every name for their folder is taken")

    def _prune(self, scope: Scope, own: Path) -> int:
        """Leave the newest results folders this made itself, and those of runs that go on. Answered by the number of
        the next one: which is newest goes by that, since a clock can be set back."""
        going = {run.folder for run in self.of(scope) if not run.over}
        numbered = {path: int(named[1]) for path in own.iterdir() if (named := _FOLDER.match(path.name))}
        old = sorted(
            (path for path in numbered if path.is_dir() and path not in going), key=lambda at: (numbered[at], at)
        )
        for path in old[: max(0, len(old) - KEPT + 1)]:
            if not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
        return max(numbered.values(), default=0) + 1

    def _forget(self, scope: Scope) -> None:
        ended = [run for run in self.of(scope) if run.over]
        for run in ended[: max(0, len(ended) - KEPT + 1)]:
            del self._runs[run.id]

    async def _write(self, run: FlowRun) -> None:
        try:
            await asyncio.to_thread(ResultsFolder(run.folder).write, run.ran)
            run.lost = ""
        except OSError as exc:
            self._is_lost(run, exc)

    @staticmethod
    def _is_lost(run: FlowRun, exc: OSError) -> None:
        if not run.lost:
            run.say(f"The results could not be written: {exc.strerror or exc}")
        run.lost = f"the results could not be written: {exc.strerror or exc}"

    # -- playing -----------------------------------------------------------------------------------------------------

    async def _run(self, run: FlowRun, gathered: Gathered, plays: list[tuple[Found, FlowPlay]]) -> None:
        began = self._runtime.clock()
        watching = asyncio.create_task(self._watch(run)) if run.order.watched else None
        why = ""
        try:
            why = await self._each(run, plays)
        except asyncio.CancelledError:
            why = "SimMirror ended meanwhile"
            raise
        except Exception as exc:
            # Only of what kind it is: its own words may hold what was being typed.
            logger.error("the run %s failed: %s", run.id, where(exc))
            why = f"the run itself failed: {type(exc).__name__}"
        finally:
            if watching is not None:
                watching.cancel()
            if run.stopping:
                why = why or "it was stopped"
            took = round((self._runtime.clock() - began) * 1000)
            run.now, run.player = "", None
            # What it was given to type is not kept with what is told of it.
            run.order = replace(run.order, secrets={})
            run.ran = replace(run.ran, state="stopped" if run.stopping else "ended", why=why, took_ms=took)
            try:
                ResultsFolder(run.folder).write(run.ran)
            except OSError as exc:
                self._is_lost(run, exc)

    async def _watch(self, run: FlowRun) -> None:
        while self._runtime.clock() - run.asked_at < WATCH_S:
            await self._runtime.sleep(WATCH_AGAIN_S)
        logger.info("the run %s is stopped: nobody has asked about it for %s s", run.id, WATCH_S)
        self.stop(run)

    async def _each(self, run: FlowRun, plays: list[tuple[Found, FlowPlay]]) -> str:
        """Play each; answered by why the rest were not."""
        runtime, order = self._runtime, run.order
        try:
            instance = await self._device(run)
            self._keep(run, instance, steal=order.steal)
        except (FlowTrouble, Held) as exc:
            # Nothing was played on a device: each says so, and the command ends with 3.
            for number, (found, play) in enumerate(plays, 1):
                await self._add(run, _unplayed(number, found, play, str(exc), "no_device"))
            run.say(str(exc))
            return str(exc)
        run.ran = replace(run.ran, device=_device_fields(instance))
        run.say(f"On {instance.name}")
        try:
            for number, (found, play) in enumerate(plays, 1):
                if run.stopping:
                    return ""
                driver = DeviceDriver(
                    runtime, run.caller, udid=instance.udid, steal=order.steal, may_stay=order.may_stay,
                    open_links=order.open_links, files=needs_beside(found.path, within=order.within),
                )  # fmt: skip
                # A macOS app that was started again is another instance of the same device.
                instance = runtime.manager.instance(run.scope, instance.udid) or instance
                played, film = await self._one(run, number, found, play, driver, instance)
                await self._add(run, played, film)
                if played.result.cause in ("person", "no_device"):
                    return played.result.why if number < len(plays) else ""
        finally:
            self._let_go(run)
        return ""

    def _keep(self, run: FlowRun, instance: DeviceInstance, *, steal: bool = False) -> None:
        run.hold = self._runtime.hold(run.caller, instance, steal=steal)

    def _let_go(self, run: FlowRun) -> None:
        self._runtime.drivers.release(run.hold, self._runtime.manager.instances())
        run.hold = None

    async def _one(
        self, run: FlowRun, number: int, found: Found, play: FlowPlay, driver: DeviceDriver, instance: DeviceInstance
    ) -> tuple[Played, Path | None]:
        """Play one, with its film. The device is this run's until the film is written."""
        runtime, attempts = self._runtime, itertools.count(1)
        player = FlowPlayer(
            driver,
            places=places_of(instance),
            secrets=run.order.secrets.get,
            number=lambda: _number(run.ran.seed, found.name, play.row.name if play.row else "", next(attempts)),
            clock=runtime.clock,
            sleep=runtime.sleep,
        )
        run.now = play.name
        run.say(play.name)
        began = runtime.clock()
        filmed, notes = await self._film(run, instance, play.name)
        film: Path | None = None
        try:
            if run.stopping:
                result = FlowResult("not_judged", (), "it was stopped", "stopped", play.row.name if play.row else "")
            else:
                run.player = player
                self._let_go(run)
                result = await player.run(play.walkthrough, row=play.row, told=lambda event: _tell(run, event))
        finally:
            # Given up here, a film ends with its device (`DeviceManager.shutdown`): nothing waits for it.
            run.player = None
        took = round((runtime.clock() - began) * 1000)
        if filmed is not None:
            if result.cause != "person":
                # Whoever took the device from it keeps it.
                with suppress(Held):
                    self._keep(run, instance)
            film, said = await self._cut(instance, filmed)
            notes += said
        notes += [f"not put back on the device: {what}" for what in driver.left]
        walkthrough = play.walkthrough
        played = Played(
            number, found.name, play.name, result, walkthrough.id, walkthrough.tags, took,
            checked_in(walkthrough, result.steps), tuple(notes),
        )  # fmt: skip
        run.say(play_line(played))
        for note in notes:
            run.say(f"note: {note}")
        return played, film

    async def _add(self, run: FlowRun, played: Played, film: Path | None = None) -> None:
        before = len(played.notes)
        try:
            played = await asyncio.to_thread(ResultsFolder(run.folder).keep, played, film)
            for note in played.notes[before:]:
                run.say(f"note: {note}")
            if played.film:
                run.say(f"Recording: {run.folder / played.film}")
        except OSError as exc:
            self._is_lost(run, exc)
        if film is not None and played.film:
            # The one of the recordings folder was made for this: it is not kept twice.
            with suppress(RecordingRefused):
                self._runtime.recordings.delete(self._runtime.config.get(run.scope), film.stem)
        run.ran = replace(run.ran, played=(*run.ran.played, played))
        await self._write(run)

    # -- the film ----------------------------------------------------------------------------------------------------

    async def _film(self, run: FlowRun, instance: DeviceInstance, name: str) -> tuple[RecordingRun | None, list[str]]:
        """Begin its film, where one can be made. Without one it is played all the same, and says why."""
        if not run.order.film:
            return None, []
        runtime = self._runtime
        config = runtime.config.get(run.scope)
        try:
            filmed = await runtime.recordings.start(
                instance,
                config,
                runtime.manager.control(instance),
                by=run.caller.title,
                by_key=run.caller.key,
                options=RecordingOptions.from_config(
                    config, format="mp4", label=slug(name), max_seconds=MAX_SECONDS[1], status_bar=False
                ),
            )
        except (RecordingRefused, DeviceControlError, OSError) as exc:
            return None, [f"there is no film: {exc}"]
        return filmed, []

    async def _cut(self, instance: DeviceInstance, filmed: RecordingRun) -> tuple[Path | None, list[str]]:
        """End the film: its file, or why there is none. A recording that somebody else began is left alone."""
        recordings = self._runtime.recordings
        if (instance.recording or recordings.ended(instance)) is not filmed:
            return None, [
                "there is no film: somebody ended it meanwhile, and what there is of it is with the recordings"
            ]
        try:
            stopped = await recordings.stop(instance)
        except (RecordingRefused, DeviceControlError, OSError) as exc:
            return None, [f"there is no film: {exc}"]
        kept = stopped["recording"]
        file = next((Path(one["path"]) for one in kept["files"] if one["path"].endswith(".mp4")), None)
        return (file, []) if file is not None else (None, ["the film is with the recordings: it is still being made"])

    # -- the device --------------------------------------------------------------------------------------------------

    async def _device(self, run: FlowRun) -> DeviceInstance:
        """The device, running and ready to be played on."""
        runtime, scope = self._runtime, run.scope
        why = await runtime.refusal(scope)
        if why:
            raise FlowTrouble(why, "no_device")
        try:
            udid = await self._udid(run)
            instance = await runtime.manager.ensure(scope, udid, unchosen="ask")
            context = replace(runtime.tool_context(run.caller).alone_on(instance.udid), sleep=runtime.sleep)
            until = runtime.clock() + START_S
            while True:
                if run.stopping:
                    raise FlowTrouble("it was stopped before the device was ready", "no_device")
                try:
                    return await ready_device(context)
                except ToolRefused as exc:
                    if exc.code != "not_ready" or runtime.clock() >= until:
                        raise
        except (SimulatorUnavailable, ToolRefused, DeviceControlError) as exc:
            raise FlowTrouble(str(exc), "no_device") from exc

    async def _udid(self, run: FlowRun) -> str | None:
        """The device named by the order, else the caller's own; None for its scope's."""
        wanted, runtime = run.order.device, self._runtime
        if not wanted:
            return runtime.tool_context(run.caller).udid
        listed = await runtime.manager.devices(run.scope)
        named = [one for one in listed if one["udid"] == wanted]
        named = named or [one for one in listed if one["name"].casefold() == wanted.casefold()]
        if len(named) == 1:
            return named[0]["udid"]
        shown = "\n".join(f"  {one['name']} · {one['runtime']} · udid {one['udid']}" for one in named or listed[:20])
        if named:
            raise FlowTrouble(f"{len(named)} devices are called {wanted}. Name one by its udid:\n{shown}", "no_device")
        raise FlowTrouble(f"there is no device {wanted}. There is:\n{shown or '  none'}", "no_device")


def _plays(found: Found, order: FlowOrder) -> tuple[FlowPlay, ...]:
    assert found.walkthrough is not None
    asked = found.walkthrough if order.retry is None else replace(found.walkthrough, retry=order.retry)
    return walkthrough_plays(asked)


def _unplayed(number: int, found: Found, play: FlowPlay, why: str, cause: Cause) -> Played:
    row = play.row.name if play.row is not None else ""
    result = FlowResult("not_judged", (), why, cause, row)
    return Played(number, found.name, play.name, result, play.walkthrough.id, play.walkthrough.tags)


def _number(seed: int, file: str, row: str, attempt: int) -> str:
    """What ``{n}`` is: seven digits that are the same for the same seed, file, row and try, and no others'."""
    said = "\0".join([str(seed), file, row, str(attempt)]).encode()
    return f"{int.from_bytes(hashlib.sha256(said).digest()[:8], 'big') % 10_000_000:07d}"


def _tell(run: FlowRun, event: FlowEvent) -> None:
    if event.kind == "ended_step" and event.step is not None:
        run.say(step_line(event.step))
    elif event.kind == "again":
        run.say(f"It failed, and is tried again: try {event.attempt + 1}")


def _device_fields(instance: DeviceInstance) -> dict[str, Any]:
    return {"name": instance.name, "udid": instance.udid, "kind": instance.kind}


def places_of(instance: DeviceInstance) -> Collection[str]:
    """What a walkthrough may call this device in ``on`` and ``only``: what it is, and whether it is a real one."""
    if instance.kind == "mac":
        return {"mac"}
    if instance.kind == "android":
        real, screen = instance.udid.startswith(f"{PHONE_PREFIX}-"), instance.screen
        tablet = screen is not None and min(screen.width_pt, screen.height_pt) >= TABLET_DP
        return {"android", "tablet" if tablet else "phone", "device" if real else "emulator"}
    here = "device" if instance.kind == "physical" else "simulator"
    return {"ios", here, *(("ipad", "tablet") if "ipad" in instance.name.casefold() else ("iphone", "phone"))}


def checked_in(walkthrough: Walkthrough, steps: Collection[FlowStep]) -> int:
    """How many things were seen as they must be, over the steps that passed."""
    return sum(_checks(walkthrough, step.number) for step in steps if step.state == "passed")


def _checks(walkthrough: Walkthrough, number: str) -> int:
    among: tuple[Step, ...] = walkthrough.steps
    step: Step | None = None
    for place in number.split("."):
        step = among[int(place) - 1]
        used = walkthrough.parts.get(str(step.act.words)) if step.act is not None and step.act.verb == "use" else None
        among = used.steps if used is not None else ()
    return len(step.see) + len(step.gone) if step is not None else 0
