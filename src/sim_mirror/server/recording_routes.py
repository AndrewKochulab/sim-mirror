# SPDX-License-Identifier: Apache-2.0
"""What a person's page does with recordings: makes one, and looks through, saves and deletes what was kept.

* ``POST /recording`` -- start recording the device's screen, as the settings say, or with the ``format``, ``width``,
  ``quality``, ``preset``, ``also``, ``max_seconds`` or ``label`` the body asks for; ``DELETE /recording`` -- stop and
  keep it, or answer the one that stopped by itself, once kept or after a while still rendering (`RecordingStopped`);
  ``GET /recordings`` -- the recordings kept, and those still being rendered (`RecordingList`); with
  ``?pictures=true`` the pictures kept too, in the same list;
  ``GET /recordings/{name}`` -- one of their files, only ever one the recordings folder holds;
* ``DELETE /recordings/{id}`` -- delete a film or a picture, and ``POST /recordings/{id}/back`` bring it back for a few
  seconds after;
* ``POST /recordings/{id}/copy`` -- keep a small copy of a film beside it; ``POST /recordings/{id}/show`` -- show one in
  the Finder of the Mac.

Making one acts on the scope's own device, or on the one named by ``?udid=``; what was kept is the scope's, whichever
device it is of.
"""

from __future__ import annotations

import sys
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from sim_mirror.config.model import SimConfig
from sim_mirror.core.actions import ActionError
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.recordings import (
    BACK_FOR_S,
    LABEL_LENGTH,
    MAX_SECONDS,
    WIDTHS,
    RecordingOptions,
    RecordingRefused,
    Recordings,
)
from sim_mirror.core.runtime import Runtime
from sim_mirror.platform.macos import show_in_finder
from sim_mirror.scope import Scope
from sim_mirror.seams import Caller
from sim_mirror.server.envelope import ok

#: Who is asking.
Asked = Callable[[Request], Awaitable[tuple[Runtime, Scope]]]
#: Who is asking, and about which of the scope's devices.
OnDevice = Callable[[Request, "str | None"], Awaitable[tuple[Runtime, Scope, "str | None"]]]
#: What a kept file is served as.
MEDIA_TYPES = {".mp4": "video/mp4", ".gif": "image/gif", ".png": "image/png", ".jpg": "image/jpeg"}
#: Who a recording a page starts is by.
PERSON = "person"
#: Where on the screen, as a share of it.
Share = Annotated[float, Field(ge=0, le=1)]


class RecordingAsked(BaseModel):
    format: Literal["mp4", "gif", "both"] | None = None
    width: int | None = Field(default=None, ge=WIDTHS[0], le=WIDTHS[1])
    quality: Literal["low", "medium", "high"] | None = None
    preset: Literal["pr"] | None = None
    also: Literal["pr"] | None = None
    max_seconds: int | None = Field(default=None, ge=MAX_SECONDS[0], le=MAX_SECONDS[1])
    label: str | None = Field(default=None, min_length=1, max_length=LABEL_LENGTH)
    fps: Literal[30, 60, 120] | None = None
    #: Only what is here on the screen, as shares of its width and height: the smallest thing there that has a name.
    around: tuple[Share, Share] | None = None


class CopyAsked(BaseModel):
    preset: Literal["pr"] = "pr"


async def part_at(
    current: Runtime, scope: Scope, instance: DeviceInstance, around: tuple[float, float] | None
) -> tuple[float, float, float, float] | None:
    """The part of the screen a recording keeps: the smallest thing at this place of it that has a name. None for all
    of it, when no place is named."""
    if around is None:
        return None
    limit = current.config.get(scope).snapshot_max_elements
    person = Caller(scope, PERSON, PERSON)
    snapshot = await current.actions.read(instance, person, limit)
    interface, screen = instance.interface, instance.screen
    assert interface is not None and screen is not None, "a device just read has a screen"
    under = snapshot.at(*interface.on_interface(around[0] * screen.width_pt, around[1] * screen.height_pt))
    if not under:
        raise RecordingRefused("there is nothing there to record by itself; press something else")
    return await current.actions.region(instance, person, under[0].ref, limit)


@contextmanager
def refused() -> Iterator[None]:
    """What cannot be done is a conflict, with why."""
    try:
        yield
    except (RecordingRefused, ActionError) as exc:
        raise HTTPException(409, str(exc)) from exc


def on_a_mac() -> bool:
    return sys.platform == "darwin"


def add_recording_routes(
    router: APIRouter, asked: Asked, on_device: OnDevice, which: Callable[..., str | None]
) -> None:
    """Add these routes to a person's router: `asked` and `on_device` answer who asks, and `which` reads ``?udid=``."""

    @router.get("/recordings")
    async def recording_list(
        request: Request, pictures: bool = False, udid: str | None = Depends(which)
    ) -> dict[str, Any]:
        """The scope's recordings kept, newest first -- with the pictures kept among them when asked for -- the one
        under way on its device, or on the one named, and those still being rendered."""
        current, scope, udid = await on_device(request, udid)
        instance = current.manager.instance(scope, udid)
        running = instance.recording.state(current.manager.now()) if instance and instance.recording else None
        config = current.config.get(scope)
        kept = current.recordings
        if pictures:
            listed = kept.with_pictures(config, [one.name for one in current.manager.scope_instances(scope)])
        else:
            listed = kept.listing(config)
        offers = ["delete", *(["copy"] if await kept.can_copy(config) else []), *(["show"] if on_a_mac() else [])]
        return ok({"recordings": listed, "recording": running, "finishing": kept.finishing(config), "offers": offers})

    @router.get("/recordings/{name}")
    async def recording_file(name: str, request: Request) -> FileResponse:
        """One kept recording's file, to watch or download: the scope's, whichever device it was recorded on."""
        current, scope = await asked(request)
        path = current.recordings.file(current.config.get(scope), name)
        if path is None:
            raise HTTPException(404, f"there is no recording {name!r}")
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix, "application/octet-stream"), filename=name)

    async def one_kept(request: Request, identifier: str) -> tuple[Recordings, SimConfig]:
        """The recordings a request asks about, with the scope's settings; not found when none of them has this id."""
        current, scope = await asked(request)
        config = current.config.get(scope)
        if not current.recordings.holds(config, identifier):
            if current.recordings.being_made(config, identifier):
                raise HTTPException(409, "it is still being made; it is there in a moment")
            raise HTTPException(404, "it is not there any more")
        return current.recordings, config

    @router.delete("/recordings/{identifier}")
    async def recording_delete(identifier: str, request: Request) -> dict[str, Any]:
        """Delete a film or a picture. ``back_for_s`` is how long it can be brought back."""
        recordings, config = await one_kept(request, identifier)
        with refused():
            recordings.delete(config, identifier)
        return ok({"id": identifier, "back_for_s": BACK_FOR_S})

    @router.post("/recordings/{identifier}/back")
    async def recording_back(identifier: str, request: Request) -> dict[str, Any]:
        """Bring back what was deleted a moment ago."""
        current, scope = await asked(request)
        with refused():
            back = current.recordings.bring_back(current.config.get(scope), identifier)
        if not back:
            raise HTTPException(404, "it is gone: that was a while ago")
        return ok({"id": identifier})

    @router.post("/recordings/{identifier}/copy")
    async def recording_copy(identifier: str, request: Request, body: CopyAsked | None = None) -> dict[str, Any]:
        """Keep a copy of a film beside it, as small as a pull request takes."""
        recordings, config = await one_kept(request, identifier)
        with refused():
            return ok({"recording": await recordings.copy(config, identifier, (body or CopyAsked()).preset)})

    @router.post("/recordings/{identifier}/show")
    async def recording_show(identifier: str, request: Request) -> dict[str, Any]:
        """Show a film or a picture in the Finder of the Mac it is kept on."""
        recordings, config = await one_kept(request, identifier)
        path = recordings.shown_at(config, identifier)
        if path is None or not await show_in_finder(path):
            raise HTTPException(409, "the Finder did not open it")
        return ok({"id": identifier})

    @router.post("/recording")
    async def recording_start(
        request: Request, body: RecordingAsked | None = None, udid: str | None = Depends(which)
    ) -> dict[str, Any]:
        """Start recording the scope's device -- or the one of its devices named -- as its settings say."""
        current, scope, udid = await on_device(request, udid)
        instance = current.manager.instance(scope, udid)
        if instance is None or instance.session is None:
            raise HTTPException(409, "the device is not running; start it first")
        config = current.config.get(scope)
        with refused():
            wanted = body or RecordingAsked()
            options = RecordingOptions.from_config(
                config,
                format=wanted.format,
                width=wanted.width,
                quality=wanted.quality,
                preset=wanted.preset,
                also=wanted.also,
                max_seconds=wanted.max_seconds,
                label=wanted.label,
                fps=wanted.fps,
                crop=await part_at(current, scope, instance, wanted.around),
            )
            control = current.manager.control(instance)
            await current.recordings.start(instance, config, control, by=PERSON, options=options)
        assert instance.recording is not None
        return ok({"recording": instance.recording.state(current.manager.now())})

    @router.delete("/recording")
    async def recording_stop(request: Request, udid: str | None = Depends(which)) -> dict[str, Any]:
        """Stop recording the scope's device -- or the one of its devices named -- and keep what was recorded, or answer
        the recording that stopped by itself."""
        current, scope, udid = await on_device(request, udid)
        instance = current.manager.instance(scope, udid)
        if instance is None or (instance.recording is None and current.recordings.ended(instance) is None):
            raise HTTPException(409, "nothing is being recorded")
        with refused():
            return ok(await current.recordings.stop(instance))
