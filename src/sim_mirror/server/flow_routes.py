# SPDX-License-Identifier: Apache-2.0
"""Runs of walkthroughs for `sim-mirror run`: begin one, ask how it stands, end it.

    POST   {prefix}          begin; the answer has the run's id
    GET    {prefix}/{id}     what was said since a line, waiting for more
    DELETE {prefix}/{id}     end it before the next thing is done

These read any file of the person's and take the secrets their files ask for, so they are for whoever holds the daemon's
admin token alone, and no host mounts them. A secret comes in the body, is kept while its run goes on, and is said
nowhere: what is wrong with a body is said by the field's name.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from sim_mirror.flows.device_driver import link_kinds
from sim_mirror.flows.results import fields
from sim_mirror.flows.runs import FlowOrder, FlowRun, RunRefused
from sim_mirror.flows.schema import RETRY_MAX, SEEDS
from sim_mirror.scope import Scope
from sim_mirror.seams import Caller
from sim_mirror.server.envelope import RuntimeSource, ok, running

BODY_MAX = 256 * 1024
#: How long one question about a run may wait for something new, and how often it looks.
WAIT_MAX_S, LOOK_S = 20, 0.2
#: What a run begun at a terminal is called where agents and viewers are told who has the device.
TITLE = "sim-mirror run"


def create_flow_router(
    runtime: RuntimeSource, admin: Callable[[Request], None], named: Callable[[str], Scope]
) -> APIRouter:
    """The routes. `admin` refuses whoever does not hold the admin token, and `named` answers a scope by its id."""
    router = APIRouter()

    def known(request: Request, run_id: str) -> FlowRun:
        admin(request)
        try:
            return running(runtime).walkthroughs.get(run_id)
        except RunRefused as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.post("")
    async def begin(request: Request) -> dict[str, Any]:
        admin(request)
        raw = await request.body()
        try:
            body = json.loads(raw) if len(raw) <= BODY_MAX else None
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise HTTPException(400, f"a run is asked for with a JSON object of at most {BODY_MAX // 1024} KB")
        current, scope = running(runtime), named(_words(body, "scope"))
        order = _order(body)
        if current.config.get(scope).agent_observe and body.get("confirm") is not True:
            raise HTTPException(
                403, "observe mode is on (agent.observe), and a walkthrough touches the device: --confirm plays it"
            )
        key = f"run:{scope.id}"
        try:
            run = await current.walkthroughs.start(Caller(scope, key=key, title=TITLE), order)
        except RunRefused as exc:
            raise HTTPException(409, str(exc)) from exc
        return ok(_said(run, 0))

    @router.get("/{run_id}")
    async def ask(
        run_id: str, request: Request, since: int = Query(0, ge=0), wait_s: int = Query(0, ge=0, le=WAIT_MAX_S)
    ) -> dict[str, Any]:
        run = known(request, run_id)
        until = asyncio.get_running_loop().time() + wait_s
        while not run.over and run.since(since)[1] <= since and asyncio.get_running_loop().time() < until:
            await asyncio.sleep(LOOK_S)
        return ok(_said(run, since))

    @router.delete("/{run_id}")
    async def end(run_id: str, request: Request) -> dict[str, Any]:
        run = known(request, run_id)
        running(runtime).walkthroughs.stop(run)
        return ok(_said(run, 0))

    return router


def _said(run: FlowRun, since: int) -> dict[str, Any]:
    lines, following = run.since(since)
    over = {"exit_code": run.exit_code, "result": fields(run.ran)} if run.over else {}
    data = {"id": run.id, "over": run.over, "lines": lines, "next": following, "folder": str(run.folder)}
    return {**data, "lost": run.lost, **over}


def _bad(name: str, what: str) -> HTTPException:
    return HTTPException(400, f"{name} must be {what}")


def _words(body: dict[str, Any], name: str) -> str:
    value = body.get(name, "")
    if not isinstance(value, str) or "\x00" in value:
        raise _bad(name, "text")
    return value


def _path(body: dict[str, Any], name: str) -> Path | None:
    value = _words(body, name)
    if not value:
        return None
    if not Path(value).is_absolute():
        raise _bad(name, "a whole path, from the root")
    return Path(value)


def _yes(body: dict[str, Any], name: str, usual: bool = False) -> bool:
    value = body.get(name, usual)
    if not isinstance(value, bool):
        raise _bad(name, "true or false")
    return value


def _whole(body: dict[str, Any], name: str, low: int, high: int) -> int | None:
    value = body.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise _bad(name, f"a whole number from {low} to {high}")
    return value


def _order(body: dict[str, Any]) -> FlowOrder:
    path = _path(body, "path")
    if path is None:
        raise _bad("path", "the file or the folder to play")
    tags, secrets = body.get("tags", []), body.get("secrets", {})
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise _bad("tags", "a list of words")
    try:
        open_links = link_kinds(body.get("open_links", []))
    except ValueError as exc:
        raise _bad("open_links", str(exc)) from None
    if not isinstance(secrets, dict) or not all(isinstance(value, str) for value in secrets.values()):
        raise _bad("secrets", "text by its name")
    return FlowOrder(
        path,
        within=_path(body, "within"),
        tags=tuple(tags),
        device=_words(body, "device"),
        seed=_whole(body, "seed", *SEEDS),
        retry=_whole(body, "retry", 0, RETRY_MAX),
        results=_path(body, "results"),
        film=_yes(body, "film", True),
        may_stay=_yes(body, "may_stay"),
        open_links=open_links,
        steal=_yes(body, "steal"),
        secrets=secrets,
        watched=True,
    )
