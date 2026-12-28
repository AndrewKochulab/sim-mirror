# SPDX-License-Identifier: Apache-2.0
"""``sim-mirror run``: play a walkthrough, or a folder of them, and say what came of it.

    sim-mirror run walkthroughs --device "iPhone 17 Pro" --results results

It needs no viewer and no agent, so a build server runs it as it stands. The daemon plays; this asks it to, and shows
each step as it is done. It ends with

    0  all passed -- also one that passed only when it was tried again, which it says
    1  one failed
    2  a file has a fault, and nothing was played
    3  there is no device to play on, or nobody chose one
    4  something was not judged: nobody can tell whether it passes

The files are read here first, so a fault is told with no device, no daemon and no Mac. Ctrl-C ends the run and gives
the device back what it had. A secret a file asks for is read from ``WALKTHROUGH_SECRET_<NAME>``: those a file names go
to the daemon, and nothing else of the environment does.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sim_mirror.cli.context import CliContext
from sim_mirror.cli.devices import SCOPE_HELP
from sim_mirror.config.writer import ConfigError
from sim_mirror.daemon.tokens import TokenRefused
from sim_mirror.flows.device_driver import link_kinds
from sim_mirror.flows.gather import Found, gather, secrets_of
from sim_mirror.flows.model import Fault
from sim_mirror.flows.results import NOT_JUDGED, Ran, ResultsFolder, fields, summary
from sim_mirror.flows.schema import RETRY_MAX, SEEDS
from sim_mirror.mcp.launcher import DaemonClient, DaemonUnavailable, ensure_daemon
from sim_mirror.scope import InvalidScope

RUNS = "/api/v1/admin/walkthroughs"
SECRET_ENV = "WALKTHROUGH_SECRET_"
STOPPING = "stopping: the device is given back what it had"
_NOT_REACHED = (ConfigError, DaemonUnavailable, InvalidScope, TokenRefused)
#: How long one question about the run waits for something new, and how long beginning one and each answer may take.
WAIT_S, ANSWER_S = 10, 60.0


def _between(low: int, high: int) -> Any:
    def whole(raw: str) -> int:
        try:
            value = int(raw)
        except ValueError:
            value = low - 1
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"a whole number from {low} to {high}")
        return value

    return whole


def _link_kind(raw: str) -> str:
    try:
        return next(iter(link_kinds([raw])))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def register(commands: Any) -> None:
    command = commands.add_parser(
        "run",
        help="play a walkthrough, or a folder of them",
        description="Play a walkthrough, or a folder of them. Ends with 0 when all passed, 1 when one failed, 2 when a "
        "file has a fault, 3 without a device to play on, 4 when something was not judged.",
        epilog=f"A secret that a file asks for is read from {SECRET_ENV}<NAME>.",
    )
    command.add_argument("path", type=Path, metavar="FILE", help="a walkthrough's file, or a folder")
    command.add_argument("--device", default="", help="the device, by its name or its udid; else the project's own")
    command.add_argument(
        "--tag", action="append", default=[], metavar="TAG", help="only those with this tag; can be given again"
    )
    command.add_argument(
        "--seed", type=_between(*SEEDS), metavar="NUMBER", help="an earlier result's seed: {n} is the same again"
    )
    command.add_argument(
        "--retry",
        type=_between(0, RETRY_MAX),
        metavar="TIMES",
        help=f"try again what failed, up to {RETRY_MAX} times, in place of what each file says",
    )
    command.add_argument(
        "--results", type=Path, metavar="FOLDER", help="write result.json, junit.xml, films, pictures and logs here"
    )
    command.add_argument("--json", action="store_true", help="print the result as JSON, and the steps on stderr")
    command.add_argument("--no-film", action="store_true", help="keep no film")
    command.add_argument(
        "--open-links",
        action="append",
        default=[],
        type=_link_kind,
        metavar="KIND",
        help="let a file open links of this kind on a real device: notes, tel; can be given again",
    )
    command.add_argument(
        "--may-stay",
        action="store_true",
        help="let a file leave on the device what nothing can take back: pictures in its library, a push message",
    )
    command.add_argument("--confirm", action="store_true", help="play also where agents only observe (agent.observe)")
    command.add_argument("--steal", action="store_true", help="take the device from an agent that works on it")
    command.add_argument("--scope", help=SCOPE_HELP)
    command.set_defaults(handler=run)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(args: argparse.Namespace, ctx: CliContext) -> int:
    path = (args.path if args.path.is_absolute() else ctx.cwd / args.path).absolute()
    # Parts and pictures may stand beside the walkthroughs' folder, in the project this is run in.
    within = ctx.cwd if path.resolve().is_relative_to(ctx.cwd.resolve()) else None
    found = gather(path, within=within, tags=args.tag)
    ran = Ran(asked=args.path.name or str(path), started_at=_now(), state="ended", faulty=found.faulty, why=found.why)
    ran = replace(ran, linked=found.linked)
    if found.faulty or found.why:
        for line in summary(ran):
            ctx.complain(line)
        if not path.exists():
            # The same as a fault to whoever reads the results: it ends with 2.
            ran = replace(ran, faulty=(Found(ran.asked, path, None, (Fault(1, found.why),)),))
        _leave(args, ctx, ran)
        if args.json:
            ctx.say(json.dumps(fields(ran), ensure_ascii=False, indent=1))
        return ran.exit_code
    names = sorted({name for one in found.files if one.walkthrough for name in secrets_of(one.walkthrough)})
    secrets = {name: ctx.env[SECRET_ENV + name] for name in names if ctx.env.get(SECRET_ENV + name)}
    for name in names:
        if name not in secrets:
            ctx.complain(f"a secret is asked for, and {SECRET_ENV}{name} does not say it")
    results = _results(args, ctx)
    asked = {
        "path": str(path),
        "within": str(within) if within is not None else "",
        "tags": args.tag,
        "device": args.device,
        "seed": args.seed,
        "retry": args.retry,
        "results": str(results) if results else "",
        "film": not args.no_film,
        "open_links": args.open_links,
        "may_stay": args.may_stay,
        "confirm": args.confirm,
        "steal": args.steal,
        "secrets": secrets,
    }
    try:
        client = ctx.client()
        ensure_daemon(client, ctx.start_daemon)
        said = _begun(client, {"scope": ctx.scope(args.scope).id, **asked}, ctx)
    except _NOT_REACHED as exc:
        ctx.complain(f"sim-mirror: {exc}")
        _leave(args, ctx, replace(ran, why=str(exc)))
        return NOT_JUDGED
    try:
        return _followed(client, said, ctx, as_json=args.json)
    except _NOT_REACHED as exc:
        # Not 1, which says that a walkthrough failed. What came of it so far is in its folder, and is no pass.
        ctx.complain(f"sim-mirror: {exc}")
        return NOT_JUDGED


def _results(args: argparse.Namespace, ctx: CliContext) -> Path | None:
    return (ctx.cwd / args.results).absolute() if args.results else None


def _leave(args: argparse.Namespace, ctx: CliContext, ran: Ran) -> None:
    """Write what came of a run that never began, so that no earlier pass stands there in its place."""
    folder = _results(args, ctx)
    if folder is None:
        return
    try:
        ResultsFolder(folder).write(ran)
    except OSError as exc:
        ctx.complain(f"the results could not be written: {exc.strerror or exc}")


def _begun(client: DaemonClient, asked: dict[str, Any], ctx: CliContext) -> dict[str, Any]:
    """Begin the run. Ctrl-C meanwhile ends it too: the answer, which names the run, is waited for."""
    with ThreadPoolExecutor(1) as beside:
        answer = beside.submit(client.admin, "POST", RUNS, asked, timeout=ANSWER_S)
        try:
            said: dict[str, Any] = answer.result()
        except KeyboardInterrupt:
            ctx.complain(STOPPING)
            said = answer.result()
            client.admin("DELETE", f"{RUNS}/{said['id']}")
        return said


def _followed(client: DaemonClient, said: dict[str, Any], ctx: CliContext, *, as_json: bool) -> int:
    """Show the run as it goes on, and answer what it ends with."""
    tell = ctx.complain if as_json else ctx.say
    at = f"{RUNS}/{said['id']}"
    while True:
        try:
            for line in said["lines"]:
                tell(line)
            if said["over"]:
                break
            following = said["next"]
            said = client.admin("GET", f"{at}?since={following}&wait_s={WAIT_S}", timeout=ANSWER_S)
        except KeyboardInterrupt:
            ctx.complain(STOPPING)
            following = said["next"]
            client.admin("DELETE", at)
            said = {**said, "lines": [], "over": False, "next": following}
    result = said["result"]
    counts = result["counts"]
    if not as_json:
        ctx.say("")
        names = (("passed", "passed"), ("flaky", "flaky"), ("failed", "failed"), ("not_judged", "not judged"))
        ctx.say(", ".join(f"{counts[key]} {word}" for key, word in names if counts[key]) or "nothing was played")
        if result["why"]:
            ctx.say(result["why"])
        ctx.say(f"Results: {said['folder']}")
    if said["lost"]:
        ctx.complain(said["lost"])
    if as_json:
        ctx.say(json.dumps({**result, "folder": said["folder"]}, ensure_ascii=False, indent=1))
    return int(said["exit_code"])
