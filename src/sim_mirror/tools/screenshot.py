# SPDX-License-Identifier: Apache-2.0
"""`sim_screenshot`: a JPEG of the screen or a region of it, or several to see an animation -- shown to the agent,
saved to a file for evidence, or both.

With ``press`` (a ref or a point), the pictures are taken while a finger is held there for ``hold_ms`` -- a pressed
state, seen without racing a tap (`core.pressed`); the call then drives the device, as `sim_act` does.

A file is saved only inside a folder the agent may write to: the folder it named for its builds (`build.folders`), the
folder its client works in (its MCP roots), the scope's own folder, the recording folder (`recording.folder`), or
another checkout of the repository the scope's folder is in -- its main checkout or a linked worktree, known from git's
files as a build knows one (`build.checkouts`), never the git folder itself. A file name or a relative path is taken in
the folder it named for its builds, else the scope's folder, else the first of the others; a
path that leads out of them -- by ``..`` or by a link, followed first -- is refused. Each file is written whole, for its
owner alone (0600), and folders missing under an allowed one are made.

The screen arrives as a JPEG, so ``.jpg`` and ``.jpeg`` are saved as they came; ``.png`` is the same picture written
again as a PNG by Pillow, which SimMirror already decodes screenshots with -- lossless from then on, but no sharper
than the JPEG it was made from.
"""

from __future__ import annotations

import asyncio
import io
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from PIL import Image

from sim_mirror.build.checkouts import GIT, Checkout, checkout_of, home_checkout
from sim_mirror.build.provider import kept_folder
from sim_mirror.connectors.base import Capability, Crop, Shot
from sim_mirror.core import pressed
from sim_mirror.core.actions import ActionError
from sim_mirror.core.host_folders import in_another_hosts
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.pressed import HOLD_MS, cropped
from sim_mirror.core.recordings import default_folder
from sim_mirror.core.refusals import ObserveGuard
from sim_mirror.storage.private import write_atomic
from sim_mirror.tools.answers import device_fields, picture_fields
from sim_mirror.tools.context import ToolContext, flag_arg, make_tool, ready_device, require
from sim_mirror.tools.results import Result, ToolRefused, images
from sim_mirror.tools.schemas import SAVE_TO_MAX

#: What each file ending is saved as; a name with none gets the first.
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG"}
DEFAULT_SUFFIX = ".jpg"


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    return_image = args.get("return_image", True)
    if not isinstance(return_image, bool):
        raise ToolRefused("return_image is true or false")
    home = home_checkout(ctx.folder) if ctx.folder is not None else None
    save_to = destination(args.get("save_to"), places(ctx), home=home)
    if save_to is None and not return_image:
        raise ToolRefused("return_image: false answers only where the picture was saved: give save_to too")
    instance = await ready_device(ctx)
    lines: list[str] = []
    if args.get("press") is not None:
        shots, shown, lines = await _held(args, ctx, instance)
    else:
        shots, shown = await ctx.actions.pictures(
            instance,
            ctx.caller,
            width=args.get("width", ctx.config.screenshot_width),
            region=args.get("region"),
            frames=args.get("frames", 1),
            interval_ms=args.get("interval_ms"),
            max_elements=ctx.config.snapshot_max_elements,
        )
    lines.insert(0, f"{len(shots)} frame{'s' if len(shots) != 1 else ''} · {shots[0].width}x{shots[0].height}px")
    lines[0] += f" · {scale(shots[0], shown)}"
    files: list[Path | None] = [None] * len(shots)
    if save_to is not None:
        try:
            lines += await asyncio.to_thread(save, shots, save_to)
        except OSError as exc:
            raise ToolRefused(f"could not save to {save_to}: {exc.strerror or exc}", "failed") from exc
        files = [*numbered(save_to, len(shots))]
    note = screen_note(instance)
    if note:
        lines.append(f"note: {note}")
    result = images("\n".join(lines), [shot.jpeg for shot in shots] if return_image else [])
    if ctx.fields:
        pictures = [picture_fields(shot, shown, file) for shot, file in zip(shots, files, strict=True)]
        result["structuredContent"] = {"device": device_fields(instance), "pictures": pictures, "note": note}
    return result


async def _held(args: dict[str, Any], ctx: ToolContext, instance: DeviceInstance) -> tuple[list[Shot], Crop, list[str]]:
    """The pictures taken while a finger is held on ``press`` for ``hold_ms`` (`core.pressed`): a pressed state seen
    without racing a tap. The region is read before the finger goes down, since a press may move what it names."""
    require(ctx, instance, (Capability.INPUT_TOUCH,), "sim_screenshot's press")
    limit = ctx.config.snapshot_max_elements
    region = args.get("region")
    area = await ctx.actions.area(instance, ctx.caller, region, limit) if region is not None else None
    capture = {key: args[key] for key in ("frames", "interval_ms") if args.get(key) is not None}
    width = args.get("width", ctx.config.screenshot_width)
    capture["width"] = width
    if area is not None and isinstance(width, int) and not isinstance(width, bool) and area.width > 0:
        # The whole screen is pictured, then cut to the region: as wide as makes the region `width` pixels.
        assert instance.interface is not None
        across = round(width * instance.interface.screen.width_pt / area.width)
        capture["width"] = max(width, min(across, pressed.WIDTH_BOUNDS[1], instance.interface.screen.width_px))
    step = {"press": args["press"], "hold_ms": args.get("hold_ms", HOLD_MS), "capture": capture}
    guard = ObserveGuard.of(
        ctx.config.agent_observe,
        ctx.config.agent_observe_words,
        confirmed=flag_arg(args.get("confirm"), "confirm"),
        languages=ctx.config.agent_observe_languages,
    )
    try:
        acted = await ctx.actions.perform(
            instance, ctx.caller, [step], snapshot="none", cursor=ctx.config.agent_cursor,
            lead_ms=ctx.config.cursor_lead_ms, max_elements=limit, guard=guard,
        )  # fmt: skip
    except ActionError as exc:
        raise ToolRefused(f"nothing was pressed: {exc}", exc.code) from None
    if acted.failed or not acted.pressed or not acted.pressed[0].pictures:
        raise ToolRefused(acted.text, next((step.code for step in acted.played if step.code), "failed"))
    held = acted.pressed[0]
    assert instance.interface is not None
    screen = instance.interface.screen
    width_pt = float(screen.width_pt)
    shots = held.pictures if area is None else [cropped(shot, area, width_pt) for shot in held.pictures]
    shown = area or Crop(0.0, 0.0, width_pt, float(screen.height_pt))
    return shots, shown, acted.text.splitlines()


def scale(shot: Shot, shown: Crop) -> str:
    """How the picture's pixels stand to the points a tap or a region is given in: the points it shows, and how many
    pixels each point is -- a picture is rarely as wide in pixels as the screen is in points."""
    region = "" if (shown.x, shown.y) == (0.0, 0.0) else f" at ({_number(shown.x)},{_number(shown.y)})"
    per_point = shot.width / shown.width if shown.width > 0 else 1.0
    return (
        f"shows {_number(shown.width)}x{_number(shown.height)}pt{region}, {_number(per_point)}px per pt: taps and "
        "regions are in points"
    )


def _number(value: float) -> str:
    return f"{round(value, 2):g}"


def screen_note(instance: DeviceInstance) -> str | None:
    """Why the device's screen is not live -- its cable's picture down, the Camera not allowed, screenshots taken
    instead -- as its connector says it; None while the screen streams, or when nothing is said."""
    if Capability.STREAM_H264 in instance.capabilities:
        return None
    return instance.live_note or (instance.session.note if instance.session is not None else None)


def places(ctx: ToolContext) -> tuple[Path, ...]:
    """Where a screenshot may be saved, the folder a relative path is taken in first: the folder the agent named for
    its builds, the scope's folder, the folders the agent's client works in, then the recording folder."""
    kept = kept_folder(ctx, ctx.folder) if ctx.folder is not None else None
    own = [ctx.folder] if ctx.folder is not None else []
    found = [*([kept] if kept is not None else []), *own, *ctx.caller.roots, default_folder(ctx.config)]
    return tuple(dict.fromkeys(found))


def nowhere_else(_path: Path) -> bool:
    return False


def destination(
    value: object,
    allowed: Sequence[Path],
    *,
    home: Checkout | None = None,
    name: str = "save_to",
    suffix: str = DEFAULT_SUFFIX,
    also: Callable[[Path], bool] = nowhere_else,
) -> Path | None:
    """The file `save_to` -- or the argument `name` -- names, with every link followed, inside one of the `allowed`
    folders or a checkout of the repository of `home` -- the checkout the scope's folder is in; None for none -- or
    where `also` says so of the file. A name with no ending gets `suffix`."""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > SAVE_TO_MAX or "\x00" in value:
        raise ToolRefused(f"{name} is a file name or a path of at most {SAVE_TO_MAX} characters")
    try:
        return _named_file(value, allowed, home, name, suffix, also)
    except (OSError, ValueError, RuntimeError):
        # A home folder of nobody's, or a name longer than a file may have.
        raise ToolRefused(f"{name} is not a path a file can have on this Mac") from None


def _named_file(
    value: str, allowed: Sequence[Path], home: Checkout | None, name: str, suffix: str, also: Callable[[Path], bool]
) -> Path:
    """The file `value` names, held to what `destination` allows."""
    asked = Path(value).expanduser()
    real = (asked if asked.is_absolute() else allowed[0] / asked).resolve()
    ended = real if real.suffix else (real.parent / f"{real.name}{suffix}").resolve()
    if ended.suffix.lower() in FORMATS and not _anothers(ended, allowed) and also(ended):
        return ended
    real = _inside(real, allowed, value, home, name)
    if not real.suffix:
        if real.is_dir():
            raise ToolRefused(f"{name} names a folder, {real}: name a file in it")
        real = _inside(real.with_name(real.name + suffix).resolve(), allowed, value, home, name)
    if real.suffix.lower() not in FORMATS:
        what = "a screenshot is saved as" if name == "save_to" else "a picture is"
        raise ToolRefused(f"{name} ends in {', '.join(FORMATS)} -- {what} a JPEG or a PNG")
    if real.is_dir():
        raise ToolRefused(f"{name} names a folder, {real}: name a file in it")
    return real


def _inside(real: Path, allowed: Sequence[Path], value: str, home: Checkout | None, name: str) -> Path:
    """`real` -- a path with every link followed -- when it is inside one of the `allowed` folders or another checkout
    of `home`'s repository."""
    its = any(real.is_relative_to(place.resolve()) for place in allowed) or _in_checkout(real, home)
    if its and not _anothers(real, allowed):
        return real
    places = ", ".join(str(place) for place in allowed)
    also = " or another checkout of its repository" if home is not None else ""
    raise ToolRefused(f"{name} must be inside {places}{also}: {value} is not", "not_allowed")


def _anothers(real: Path, allowed: Sequence[Path]) -> bool:
    """Whether a file is kept for another host, which nobody names. The recording folder is the last of the `allowed`
    ones (`places`)."""
    return in_another_hosts(real, allowed[-1].resolve())


def _in_checkout(real: Path, home: Checkout | None) -> bool:
    """Whether `real` is in a checkout of `home`'s repository -- outside its git folder, which is git's alone."""
    if home is None:
        return False
    there = checkout_of(real.parent, known=home)
    if there is None or there.repository != home.repository:
        return False
    return GIT not in real.relative_to(there.top).parts and not real.is_relative_to(there.repository)


def numbered(path: Path, count: int) -> list[Path]:
    """Where each of `count` pictures goes: the file itself for one, else ``name-1.jpg``, ``name-2.jpg`` ..."""
    if count == 1:
        return [path]
    return [path.with_name(f"{path.stem}-{index}{path.suffix}") for index in range(1, count + 1)]


def encoded(shot: Shot, path: Path) -> bytes:
    """The picture as its file's ending asks: the JPEG as it came, or written again as a PNG."""
    if FORMATS[path.suffix.lower()] == "JPEG":
        return shot.jpeg
    out = io.BytesIO()
    with Image.open(io.BytesIO(shot.jpeg)) as picture:
        picture.save(out, format="PNG")
    return out.getvalue()


def save(shots: Sequence[Shot], path: Path) -> list[str]:
    """Write each picture to its file, for its owner alone, making the folders it needs; a line saying each."""
    said = []
    for shot, file in zip(shots, numbered(path, len(shots)), strict=True):
        data = encoded(shot, file)
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_atomic(file, data, mode=0o600)
        said.append(f"saved {file} · {len(data)} bytes · {shot.width}x{shot.height}px")
    return said


TOOL = make_tool("sim_screenshot", (Capability.SCREENSHOT,), run)
