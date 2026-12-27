# SPDX-License-Identifier: Apache-2.0
"""A person's routes for what an agent can do on a scope's device: its apps, its log, its state, and the checks.

`create_http_router` adds them, so a host that mounts it has them (`add_place_routes`):

* ``POST /device/rotate`` -- turn the device: ``{"to": "landscape_left"}``. Where it is and how it looks are
  ``POST /device/settings``, a way it moves along among them;
* ``POST /pictures`` -- keep a picture of the screen in the recordings folder, a PNG;
* ``GET /apps`` -- the apps installed; ``GET /apps/{bundle_id}`` -- one, with what it may use; ``POST /apps`` -- install
  a built one, from a folder the host's `Policy` allows; ``POST /apps/{bundle_id}/launch``, with ``fresh`` to start it
  from new; ``POST /apps/{bundle_id}/close``; ``POST /link`` -- open a link on the device;
* ``GET /logs`` and ``GET /crashes`` -- in pages, the newest first: ``lines`` to a page, ``skip`` for the ones read;
* ``GET /state`` -- how the device is now, and the state saved; ``PUT`` saves this one, ``DELETE`` puts the saved one
  back;
* ``GET /elements`` -- what is on the screen, as an agent reads it;
* ``POST /checks/audit``, ``/compare``, ``/looks`` and ``/motion`` -- look for problems, compare with a picture, every
  look at once, and whether it moves smoothly, each with the arguments of the agents' tool;
* ``POST /web`` -- the web page in the app, read as `sim_web` reads it, never running script of its own.

Each is the agents' tool of that name, called by a person (`Runtime.press`): the same code, the same bounds and the same
answer in fields, with its text as ``said``. A call the device's connector cannot do is refused (409), and a viewer
offers only what the capabilities in the server's hello say. A refusal's code (`core.codes`) is in `REFUSED_HEADER`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from sim_mirror.core.recordings import LABEL_LENGTH, RecordingRefused, default_folder, label_slug, recording_stem
from sim_mirror.core.runtime import Runtime
from sim_mirror.scope import Scope
from sim_mirror.server.envelope import ok
from sim_mirror.tools.results import Result
from sim_mirror.tools.schemas import WEB_ACTIONS

#: Who is asking, and about which of the scope's devices: `http_routes` answers it for every route.
OnDevice = Callable[[Request, "str | None"], Awaitable[tuple[Runtime, Scope, "str | None"]]]
#: The header a refusal's code is in, beside the reason in words.
REFUSED_HEADER = "Sim-Mirror-Refused"
#: The HTTP status of each refusal's code; the device's own standing in the way is a conflict.
STATUSES = {"bad_arguments": 400, "not_allowed": 403, "not_found": 404, "failed": 502, "unreadable": 502}
CONFLICT = 409
#: The checks, by the word a route says, and the tool that makes each.
CHECKS = {"audit": "sim_audit", "compare": "sim_compare", "looks": "sim_matrix", "motion": "sim_motion"}
#: What of a web page a person's route reads: all but running script.
WEB_READS = tuple(action for action in WEB_ACTIONS if action != "eval")


class TurnAsked(BaseModel):
    to: str = Field(max_length=32)


class PictureAsked(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=LABEL_LENGTH)
    region: str | dict[str, Any] | None = None


class InstallAsked(BaseModel):
    path: str


class OpenAsked(BaseModel):
    fresh: bool = False
    args: list[str] | None = None


class LinkAsked(BaseModel):
    url: str


class Arguments(BaseModel):
    """The arguments of an agents' tool, held to its bounds by the tool itself."""

    model_config = ConfigDict(extra="allow")


@dataclass(frozen=True)
class Page:
    """Which page of a log or of crashes."""

    bundle_id: str | None
    since_s: int | None
    lines: int | None
    skip: int | None


def page_asked(
    app: str | None = Query(None),
    since_s: int | None = Query(None),
    lines: int | None = Query(None),
    skip: int | None = Query(None),
) -> Page:
    return Page(app, since_s, lines, skip)


#: A page as a route takes it from its query.
AskedPage = Annotated[Page, Depends(page_asked)]


def answered(result: Result) -> dict[str, Any]:
    """A tool's result as a person's route answers it: its fields and its text, or the refusal it is."""
    said = result["content"][0]["text"]
    fields = result.get("structuredContent") or {}
    refusal = fields.get("refused")
    if refusal is not None:
        code = refusal["code"]
        raise HTTPException(STATUSES.get(code, CONFLICT), said, headers={REFUSED_HEADER: code})
    shown = [block for block in result["content"] if block["type"] == "image"]
    return ok({"device": None, **fields, "said": said, "passed": not result["isError"], "pictures_shown": shown})


def add_place_routes(router: APIRouter, on_device: OnDevice, which: Callable[..., str | None]) -> None:
    """Add these routes to a person's router: `on_device` answers who asks, and `which` reads ``?udid=``."""

    async def press(request: Request, udid: str | None, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        current, scope, udid = await on_device(request, udid)
        given = {name: value for name, value in arguments.items() if value is not None}
        return answered(await current.press(scope, tool, given, udid=udid))

    @router.post("/device/rotate")
    async def turn(body: TurnAsked, request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        """Turn the device, and say how the app on it then lies."""
        return await press(request, udid, "sim_device", {"action": "rotate", "to": body.to})

    @router.post("/pictures")
    async def picture(
        request: Request, body: PictureAsked | None = None, udid: str | None = Depends(which)
    ) -> dict[str, Any]:
        """Keep a picture of the screen, named like a recording: by when it was taken, the device and its label."""
        current, scope, udid = await on_device(request, udid)
        instance, asked = current.manager.instance(scope, udid), body or PictureAsked()
        try:
            stem = recording_stem(datetime.now(), instance.name if instance else "", label_slug(asked.label))
        except RecordingRefused as exc:
            raise HTTPException(400, str(exc)) from exc
        folder = default_folder(current.config.get(scope))
        arguments = {"save_to": str(folder / f"{stem}.png"), "return_image": False, "region": asked.region}
        return await press(request, udid, "sim_screenshot", arguments)

    @router.get("/apps")
    async def apps(request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_app", {"action": "list"})

    @router.post("/apps")
    async def install(body: InstallAsked, request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_app", {"action": "install", "path": body.path})

    @router.get("/apps/{bundle_id}")
    async def app(bundle_id: str, request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_app", {"action": "info", "bundle_id": bundle_id})

    @router.post("/apps/{bundle_id}/launch")
    async def open_app(
        bundle_id: str, request: Request, body: OpenAsked | None = None, udid: str | None = Depends(which)
    ) -> dict[str, Any]:
        asked = body or OpenAsked()
        arguments = {"action": "launch", "bundle_id": bundle_id, "relaunch": asked.fresh, "args": asked.args}
        return await press(request, udid, "sim_app", arguments)

    @router.post("/apps/{bundle_id}/close")
    async def close_app(bundle_id: str, request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_app", {"action": "terminate", "bundle_id": bundle_id})

    @router.post("/link")
    async def link(body: LinkAsked, request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_app", {"action": "open_url", "url": body.url})

    @router.get("/logs")
    async def log(
        request: Request,
        page: AskedPage,
        contains: str | None = Query(None, alias="filter"),
        udid: str | None = Depends(which),
    ) -> dict[str, Any]:
        return await press(request, udid, "sim_app", {"action": "logs", "filter": contains, **asdict(page)})

    @router.get("/crashes")
    async def crashes(request: Request, page: AskedPage, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_app", {"action": "crashes", **asdict(page)})

    @router.get("/state")
    async def state(request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_device", {"action": "state"})

    @router.put("/state")
    async def save_state(request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_device", {"action": "state", "baseline": "save"})

    @router.delete("/state")
    async def put_back(request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        """Put the saved state back. It stays saved, for the next time."""
        return await press(request, udid, "sim_device", {"action": "state", "baseline": "reset"})

    @router.get("/elements")
    async def elements(request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        return await press(request, udid, "sim_snapshot", {"mode": "full"})

    @router.post("/checks/{check}")
    async def checks(
        check: Literal["audit", "compare", "looks", "motion"],
        request: Request,
        body: Arguments | None = None,
        udid: str | None = Depends(which),
    ) -> dict[str, Any]:
        return await press(request, udid, CHECKS[check], body.model_dump() if body else {})

    @router.post("/web")
    async def web(request: Request, body: Arguments, udid: str | None = Depends(which)) -> dict[str, Any]:
        arguments = body.model_dump()
        if arguments.get("action") not in WEB_READS:
            raise HTTPException(400, f"action is one of {', '.join(WEB_READS)}")
        return await press(request, udid, "sim_web", arguments)
