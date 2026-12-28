# SPDX-License-Identifier: Apache-2.0
"""`sim_flow`: an agent's walkthroughs -- finding, reading, writing and playing them.

The files are where an agent may save a screenshot: its project's folders, and never the recordings
(`screenshot.reach`). What is written is read first, as a player would, so a file with a fault or a
secret in it is never saved; and only a walkthrough is ever replaced, whatever else ends in ``.yaml``.

A run is the same as `sim-mirror run`'s (`flows.runs`). In observe mode it is refused unless the call says ``confirm``,
which is also the yes to links that reach somebody else. A file that asks for a secret is not judged: an agent could
read off the screen what it had typed there, so secrets are given at a terminal.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from sim_mirror.flows.device_driver import link_kinds
from sim_mirror.flows.expand import BYTES_MAX
from sim_mirror.flows.gather import SUFFIXES, Found, check, gather, secrets_of
from sim_mirror.flows.model import WalkthroughFault
from sim_mirror.flows.read import CHARS_MAX, decoded, read_walkthrough
from sim_mirror.flows.results import PASSED, Played, fields, link_line, play_line, stem, step_line, summary
from sim_mirror.flows.runs import FlowOrder, FlowRun, FlowRuns, RunRefused
from sim_mirror.flows.schema import RETRY_MAX, SEEDS
from sim_mirror.flows.write import SecretFound, write_walkthrough
from sim_mirror.storage.private import write_atomic
from sim_mirror.tools.context import ToolContext, answer, flag_arg, make_tool, whole_arg
from sim_mirror.tools.results import Result, ToolRefused, images
from sim_mirror.tools.schemas import FLOW_ACTIONS, FLOW_TAGS_MAX, FLOW_WAIT_BOUNDS, FLOW_WAIT_S
from sim_mirror.tools.screenshot import Reach, inside_reach, reach

#: The folder looked in when a call names none.
USUAL = "walkthroughs"
#: How many lines of a run an answer shows, the last ones; how many files a list names.
SHOWN, LISTED = 25, 200
#: What tells a walkthrough, also one with a fault, from any other YAML file.
_STEPS = re.compile(r"^steps\s*:", re.M)
#: What only a walkthrough's step does. Other files with steps have `use`, `type` and `open` too.
_OWN = re.compile(
    r"(?:^[ \t]*-[ \t]+|[\[,]\s*)(?:\{\s*)?(?:press|hold|hover|scroll_to|drag|swipe|relaunch|see|gone)\s*(?::|$)", re.M
)


# -- files -------------------------------------------------------------------------------------------------------------


def _reach(ctx: ToolContext) -> Reach:
    """The folders of the agent's project: where walkthroughs may be."""
    found = reach(ctx)
    folders = tuple(folder for folder in found.folders if folder != found.kept)
    if not folders:
        raise ToolRefused("no folder is known to hold this project's walkthroughs", "not_allowed")
    return replace(found, folders=folders)


def _path(value: object, within: Reach) -> Path:
    """The file or folder a call names, with every link followed, inside the project."""
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ToolRefused("path names a walkthrough's file, or a folder of them")
    try:
        asked = Path(value).expanduser()
        real = (asked if asked.is_absolute() else within.folders[0] / asked).resolve()
        return inside_reach(real, within, value, "path")
    except (OSError, ValueError, RuntimeError):
        raise ToolRefused("path is not one a file can have on this Mac") from None


def _root(path: Path, within: Reach) -> Path:
    """The folder of the project that a path is in: a walkthrough's parts and pictures are read from no other."""
    around = [folder.resolve() for folder in within.folders if path.is_relative_to(folder.resolve())]
    return max(around, key=lambda folder: len(folder.parts), default=path if path.is_dir() else path.parent)


def _file(value: object, within: Reach) -> Path:
    path = _path(value, within)
    if path.suffix.lower() not in SUFFIXES:
        raise ToolRefused(f"a walkthrough's file ends in {' or '.join(SUFFIXES)}")
    return path


def _named(found: Found) -> tuple[str, dict[str, Any]]:
    walkthrough = found.walkthrough
    if walkthrough is None:
        fault = found.faults[0]
        more = f", and {len(found.faults) - 1} more" if len(found.faults) > 1 else ""
        said = f"{found.name}: {fault}{more}"
        return said, {"file": found.name, "name": None, "faults": [str(fault) for fault in found.faults]}
    tags = f" · {', '.join(walkthrough.tags)}" if walkthrough.tags else ""
    said = f"{found.name}: {walkthrough.name} · {len(walkthrough.steps)} steps{tags}"
    return said, {
        "file": found.name,
        "name": walkthrough.name,
        "id": walkthrough.id,
        "tags": list(walkthrough.tags),
        "steps": len(walkthrough.steps),
        "secrets": sorted(secrets_of(walkthrough)),
        "faults": [],
    }


async def _list(args: dict[str, Any], ctx: ToolContext) -> Result:
    within = _reach(ctx)
    if args.get("path") is None:
        usual = within.folders[0] / USUAL
        path = usual.resolve() if usual.is_dir() else within.folders[0].resolve()
        path = inside_reach(path, within, str(path), "path")
    else:
        path = _path(args["path"], within)
    found = await asyncio.to_thread(gather, path, within=_root(path, within))
    named = [_named(one) for one in found.files]
    lines = [f"{path}:", *(line for line, _ in named[:LISTED])] if named else [found.why]
    if len(named) > LISTED:
        lines.append(f"… and {len(named) - LISTED} more: name a folder in it")
    lines += [f"{part}: a part of another one, not played by itself" for part in found.parts]
    lines += [link_line(name) for name in found.linked]
    runs = _runs(ctx).of(ctx.scope)
    lines += [f"run {run.id}: {run.ran.asked}, {_state(run)}" for run in runs]
    data = {
        "folder": str(path),
        "walkthroughs": [one for _, one in named[:LISTED]],
        "parts": list(found.parts),
        "linked": list(found.linked),
        "runs": [{"id": run.id, "asked": run.ran.asked, "state": run.ran.state} for run in runs],
    }
    return answer(ctx, "\n".join(lines), data)


def _text_of(path: Path) -> str:
    try:
        with path.open("rb") as file:
            raw = file.read(BYTES_MAX + 1)
        return decoded(raw)
    except FileNotFoundError:
        raise ToolRefused(f"there is no file {path}", "not_found") from None
    except OSError as exc:
        raise ToolRefused(f"{path} cannot be read: {exc.strerror or exc}", "failed") from exc
    except WalkthroughFault as fault:
        raise ToolRefused(f"{path}: {fault}", "failed") from None


async def _read(args: dict[str, Any], ctx: ToolContext) -> Result:
    within = _reach(ctx)
    path = _file(args.get("path"), within)
    text = await asyncio.to_thread(_text_of, path)
    if not _STEPS.search(text):
        raise ToolRefused(f"{path} is no walkthrough", "not_found")
    found = await asyncio.to_thread(check, path, path.name, within=_root(path, within))
    faults = [str(fault) for fault in found.faults]
    said = "\n".join([*(f"fault: {fault}" for fault in faults), text])
    return answer(ctx, said, {"path": str(path), "text": text, "faults": faults})


def _is_walkthrough(text: str) -> bool:
    """Whether a file is one, with or without a fault. A build server's file has steps too, and is none."""
    if not _STEPS.search(text):
        return False
    try:
        read_walkthrough(text.encode("utf-8", "replace"))
    except WalkthroughFault:
        return _OWN.search(text) is not None
    return True


async def _write(args: dict[str, Any], ctx: ToolContext) -> Result:
    within = _reach(ctx)
    path, text = _file(args.get("path"), within), args.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > CHARS_MAX:
        raise ToolRefused(f"text is the whole file, at most {CHARS_MAX:,} letters")
    overwrite = flag_arg(args.get("overwrite"), "overwrite")
    raw = text.encode("utf-8", "replace")
    try:
        walkthrough = read_walkthrough(raw)
        write_walkthrough(walkthrough, raw)
    except WalkthroughFault as fault:
        raise ToolRefused(f"nothing was saved. {fault}") from None
    except (SecretFound, ValueError) as exc:
        raise ToolRefused(f"nothing was saved. {exc}") from None
    if path.exists():
        if not path.is_file() or not _is_walkthrough(await asyncio.to_thread(_text_of, path)):
            raise ToolRefused(f"{path} is there and is no walkthrough", "not_allowed")
        if not overwrite:
            raise ToolRefused(f"{path} is there already: overwrite: true replaces it", "not_allowed")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(write_atomic, path, raw)
    except OSError as exc:
        raise ToolRefused(f"{path} could not be saved: {exc.strerror or exc}", "failed") from exc
    # Its parts are other files: a fault there is said, and is none of this one's.
    found = await asyncio.to_thread(check, path, path.name, within=_root(path, within))
    faults = [str(fault) for fault in found.faults]
    said = [f"saved {path}: {walkthrough.name}, {len(walkthrough.steps)} steps", *(f"but {fault}" for fault in faults)]
    return answer(ctx, "\n".join(said), {"path": str(path), "name": walkthrough.name, "faults": faults})


# -- runs --------------------------------------------------------------------------------------------------------------


def _runs(ctx: ToolContext) -> FlowRuns:
    if ctx.walkthroughs is None:
        raise ToolRefused("no walkthrough is played here", "unsupported")
    return ctx.walkthroughs


def _tags(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if not (isinstance(value, list) and len(value) <= FLOW_TAGS_MAX and all(isinstance(tag, str) for tag in value)):
        raise ToolRefused(f"tags is a list of at most {FLOW_TAGS_MAX} tags")
    return tuple(value)


async def _run(args: dict[str, Any], ctx: ToolContext) -> Result:
    runs, within = _runs(ctx), _reach(ctx)
    confirmed = flag_arg(args.get("confirm"), "confirm")
    if ctx.config.agent_observe and not confirmed:
        raise ToolRefused(
            "observe mode is on: a walkthrough touches the device, so it is played only when the call says confirm: "
            "true, which is the person's to say",
            "not_allowed",
        )
    try:
        open_links = link_kinds(args.get("open_links") or [])
    except ValueError as exc:
        raise ToolRefused(f"open_links must be {exc}") from None
    path = _path(args.get("path"), within)
    order = FlowOrder(
        path,
        within=_root(path, within),
        tags=_tags(args.get("tags")),
        seed=None if args.get("seed") is None else whole_arg(args["seed"], 0, SEEDS, "seed"),
        retry=None if args.get("retry") is None else whole_arg(args["retry"], 0, (0, RETRY_MAX), "retry"),
        film=args.get("film") is None or flag_arg(args["film"], "film"),
        may_stay=flag_arg(args.get("may_stay"), "may_stay"),
        open_links=open_links,
        steal=flag_arg(args.get("steal"), "steal"),
    )
    wait_s = whole_arg(args.get("wait_s"), FLOW_WAIT_S, FLOW_WAIT_BOUNDS, "wait_s")
    run = await runs.start(ctx.caller, order)
    await runs.wait(run, wait_s)
    return _said(ctx, run)


async def _status(args: dict[str, Any], ctx: ToolContext) -> Result:
    runs = _runs(ctx)
    run = runs.get(args.get("run_id"), ctx.scope)
    await runs.wait(run, whole_arg(args.get("wait_s"), 0, FLOW_WAIT_BOUNDS, "wait_s"))
    return _said(ctx, run)


async def _stop(args: dict[str, Any], ctx: ToolContext) -> Result:
    runs = _runs(ctx)
    run = runs.get(args.get("run_id"), ctx.scope)
    if run.caller.key != ctx.caller.key and not flag_arg(args.get("steal"), "steal"):
        raise ToolRefused(f"{run.caller.title} began this run; steal: true stops it, when the person asked", "held")
    runs.stop(run)
    await runs.wait(run, whole_arg(args.get("wait_s"), FLOW_WAIT_S, FLOW_WAIT_BOUNDS, "wait_s"))
    return _said(ctx, run, asked_to_stop=True)


def _state(run: FlowRun) -> str:
    if not run.over:
        return f"{len(run.ran.played)} of {run.ran.total} played"
    return "stopped" if run.ran.state == "stopped" else summary(run.ran)[-1]


def _data(run: FlowRun) -> dict[str, Any]:
    return {"run_id": run.id, "folder": str(run.folder), "lost": run.lost, "now": run.now, **fields(run.ran)}


def _said(ctx: ToolContext, run: FlowRun, *, asked_to_stop: bool = False) -> Result:
    """How a run stands: while it goes on its last lines, and once it is over what came of it."""
    if run.over:
        return _over(ctx, run)
    lines = [f"run {run.id} goes on: {_state(run)}", *run.lines[-SHOWN:]]
    lines.append(f"sim_flow status with run_id {run.id} says more" if not asked_to_stop else "it is being stopped")
    return answer(ctx, "\n".join(lines), _data(run))


def _not_passed(ctx: ToolContext, run: FlowRun, played: Played) -> list[str]:
    lines = [f"{played.number}  {played.name} ({played.file})", f"   {play_line(played)}"]
    lines += [f"   {step_line(step)}" for step in played.result.steps[-SHOWN:]]
    if not run.had_secrets and played.result.tries and played.result.tries[-1].picture is not None:
        lines.append(f"   picture: {_picture(run, played)}")
    return lines


def _picture(run: FlowRun, played: Played) -> Path:
    return run.folder / f"pictures/{stem(played)}-try-{len(played.result.tries)}.jpg"


def _over(ctx: ToolContext, run: FlowRun, chosen: Sequence[Played] | None = None) -> Result:
    shown = [one for one in run.ran.played if one.result.outcome != "passed"][:5] if chosen is None else chosen
    lines = [f"run {run.id}: {run.ran.asked}", *summary(run.ran)]
    if run.lost:
        lines.append(run.lost)
    for one in shown:
        lines += _not_passed(ctx, run, one)
    lines += [f"note: {note}" for one in run.ran.played for note in one.notes][:SHOWN]
    lines.append(f"results: {run.folder}")
    return answer(ctx, "\n".join(lines), _data(run), error=run.exit_code != PASSED)


async def _result(args: dict[str, Any], ctx: ToolContext) -> Result:
    run = _runs(ctx).get(args.get("run_id"), ctx.scope)
    if not run.over:
        raise ToolRefused(f"run {run.id} goes on: {_state(run)}", "not_ready")
    chosen: list[Played] | None = None
    if args.get("number") is not None:
        number = whole_arg(args["number"], 1, (1, max(1, run.ran.total)), "number")
        chosen = [one for one in run.ran.played if one.number == number]
        if not chosen:
            raise ToolRefused(f"number {number} of run {run.id} was not played", "not_found")
    result = _over(ctx, run, chosen)
    if flag_arg(args.get("return_image"), "return_image"):
        if run.had_secrets:
            raise ToolRefused(
                "its pictures are not shown to an agent: it was given secrets, and a screen can show one", "not_allowed"
            )
        wanted = chosen or [one for one in run.ran.played if one.result.outcome != "passed"]
        pictured = next((one for one in wanted if one.result.tries and one.result.tries[-1].picture is not None), None)
        if pictured is None:
            raise ToolRefused("there is no picture: it passed, or its screen could not be pictured", "not_found")
        try:
            jpeg = await asyncio.to_thread(_picture(run, pictured).read_bytes)
        except OSError as exc:
            raise ToolRefused(f"its picture cannot be read: {exc.strerror or exc}", "failed") from exc
        result["content"] += images("", [jpeg])["content"][1:]
    return result


_ACTIONS = {
    "list": _list,
    "read": _read,
    "write": _write,
    "run": _run,
    "status": _status,
    "stop": _stop,
    "result": _result,
}


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    action = args.get("action")
    if not isinstance(action, str) or action not in _ACTIONS:
        raise ToolRefused(f"action is one of {', '.join(FLOW_ACTIONS)}")
    try:
        return await _ACTIONS[action](args, ctx)
    except RunRefused as exc:
        raise ToolRefused(str(exc), "not_found") from exc


TOOL = make_tool("sim_flow", (), run)
