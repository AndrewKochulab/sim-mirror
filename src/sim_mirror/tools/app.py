# SPDX-License-Identifier: Apache-2.0
"""`sim_app`: launching, quitting and installing apps, opening URLs, reading the device's log, and what is installed.

What a call may reach is checked here: a URL's scheme, a launch's arguments, and an app to install, which must be a
built ``.app`` -- an ``.apk``, or a folder of an app's split APKs, for an Android device -- inside a folder the scope
may install from (`Policy.install_roots`), with every link followed first.

``info`` says which app is installed under a bundle id, and -- for one `sim_build_run` stamped (`build.stamp`) -- the
commit it was built from, and whether that is the code in the folder builds run in now, so an agent can check before
it records or reports what the app does.

``logs`` and ``crashes`` answer a page: the newest, or -- with ``skip`` -- the one before what was read already, with
whether there is more. Each call reads the device again, so a line that came meanwhile moves the pages by one.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Any

from sim_mirror.build.provider import working_folder
from sim_mirror.build.stamp import SHA_KEY, compared, described, stamp_of
from sim_mirror.connectors.base import Capability
from sim_mirror.core.control import AppControl, AppLister, LogReader, StateProbe
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.platform.crash_reports import new_reports, reports_dir
from sim_mirror.protocol import DeviceKind
from sim_mirror.tools.answers import device_fields
from sim_mirror.tools.context import ToolContext, answer, flag_arg, make_tool, ready_device, require, whole_arg
from sim_mirror.tools.results import Result, ToolRefused
from sim_mirror.tools.schemas import APP_ACTIONS, CRASH_SINCE_S, LAUNCH_ARGS_MAX, LOG_LINES, LOG_SINCE_S, LOG_SKIP

URL_MAX = 2000
LAUNCH_ARG_MAX = 500
FILTER_MAX = 200
#: Each action, and what the device's connector must be able to do for it.
NEEDS: dict[str, Capability] = {
    "launch": Capability.APP_LAUNCH,
    "terminate": Capability.APP_LAUNCH,
    "install": Capability.APP_INSTALL,
    "open_url": Capability.OPEN_URL,
    "logs": Capability.LOGS,
    "crashes": Capability.LOGS,
    "list": Capability.APP_LAUNCH,
    "info": Capability.APP_LAUNCH,
}
ACTIONS = APP_ACTIONS
#: How far back crashes are looked for when a call does not say: a day.
CRASHES_S = 86_400
#: Schemes an agent may not open on the device: local files, inline documents, script, and the device's settings --
#: an Android intent, which names any activity, and a content provider's data among them.
REFUSED_SCHEMES = frozenset(
    {"file", "data", "javascript", "about", "x-apple.systempreferences", "prefs", "app-prefs", "intent", "content"}
)

_SCHEME = re.compile(r"\A([A-Za-z][A-Za-z0-9+.-]*):")
#: An app's id: an iOS bundle identifier, or an Android package name, which may hold an underscore.
_BUNDLE_ID = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,254}\Z")


def _bundle(value: object) -> str:
    if not isinstance(value, str) or not _BUNDLE_ID.match(value):
        raise ToolRefused(
            "bundle_id must be an app's id: a bundle identifier like com.example.Notes, or an Android package name "
            "like com.example.notes"
        )
    return value


def _launch_args(value: object) -> list[str]:
    if value is None:
        return []
    if not (
        isinstance(value, list)
        and len(value) <= LAUNCH_ARGS_MAX
        and all(isinstance(arg, str) and len(arg) <= LAUNCH_ARG_MAX and "\x00" not in arg for arg in value)
    ):
        raise ToolRefused(f"args must be a list of at most {LAUNCH_ARGS_MAX} strings")
    return value


def _url(value: object) -> str:
    match = _SCHEME.match(value) if isinstance(value, str) and len(value) <= URL_MAX else None
    if match is None:
        raise ToolRefused(f"url must be a URL with a scheme, at most {URL_MAX} characters")
    if match.group(1).lower() in REFUSED_SCHEMES:
        raise ToolRefused(f"{match.group(1)}: URLs are not opened on the device", "not_allowed")
    return match.string


def _built(path: Path, kind: DeviceKind) -> bool:
    """Whether a path is an app built for this kind of device: an ``.app`` bundle, or an ``.apk`` or a folder of an
    Android app's split APKs."""
    if kind == "android":
        return (path.suffix == ".apk" and path.is_file()) or (path.is_dir() and any(path.glob("*.apk")))
    if kind == "mac" and path.suffix == ".app" and (path / "Contents" / "Info.plist").is_file():
        return True
    return path.suffix == ".app" and (path / "Info.plist").is_file()


def installable(value: object, roots: tuple[Path, ...], kind: DeviceKind = "simulator") -> Path:
    """A built app inside a folder this scope may install from, with every link followed first."""
    what = "an .apk, or a folder of an app's split APKs" if kind == "android" else "a built .app"
    if not isinstance(value, str) or not value.startswith("/"):
        raise ToolRefused(f"path must be the absolute path of {what}")
    try:
        real = Path(value).resolve()
        built = _built(real, kind)
    except (OSError, ValueError, RuntimeError):
        raise ToolRefused(f"path must be one a file can have, of {what}") from None
    if not built:
        raise ToolRefused(f"{value} is not {what}", "not_found")
    if not any(real.is_relative_to(root.resolve()) for root in roots):
        places = ", ".join(str(root) for root in roots) or "no folder here"
        raise ToolRefused(f"only an app built inside {places} can be installed", "not_allowed")
    return real


def _page(args: dict[str, Any], rows: list[Any]) -> tuple[list[Any], bool]:
    """The page of `rows` -- oldest first -- a call asks for, and whether there are older ones."""
    most = whole_arg(args.get("lines"), 50, LOG_LINES, "lines")
    end = max(0, len(rows) - whole_arg(args.get("skip"), 0, LOG_SKIP, "skip"))
    start = max(0, end - most)
    return rows[start:end], start > 0


async def _logs(args: dict[str, Any], instance: DeviceInstance, control: LogReader) -> tuple[str, dict[str, Any]]:
    since = whole_arg(args.get("since_s"), 60, LOG_SINCE_S, "since_s")
    _page(args, [])  # a page asked for wrongly is refused before the log is read
    wanted = args.get("filter")
    if wanted is not None and (not isinstance(wanted, str) or len(wanted) > FILTER_MAX):
        raise ToolRefused(f"filter is text of at most {FILTER_MAX} characters")
    bundle = _bundle(args["bundle_id"]) if args.get("bundle_id") is not None else None
    shown = await control.logs(instance.udid, since_s=since, bundle_id=bundle)
    rows = [row for row in shown if not wanted or wanted.casefold() in row.casefold()]
    kept, more = _page(args, rows)
    said = "\n".join(kept) if kept else f"{'no more log lines' if rows else 'no log lines'} in the last {since}s"
    return said, {"lines": kept, "more": more}


async def _crashes(args: dict[str, Any], instance: DeviceInstance) -> tuple[str, dict[str, Any]]:
    """How this simulator's apps crashed: the reports the Mac's own crash reporter wrote that say they are its. They
    are all in one folder, those of other scopes' and other hosts' simulators too, and one of those is never told."""
    if instance.kind != "simulator":
        raise ToolRefused(
            "only a simulator's crash reports are on this Mac; its log says how an app ended", "unsupported"
        )
    since = whole_arg(args.get("since_s"), CRASHES_S, CRASH_SINCE_S, "since_s")
    bundle = _bundle(args["bundle_id"]) if args.get("bundle_id") is not None else None
    _page(args, [])
    found = await asyncio.to_thread(
        new_reports,
        reports_dir(os.environ),
        time.time() - since,
        bundle,
        most=LOG_SKIP[1] + LOG_LINES[1],
        udid=instance.udid,
    )
    kept, more = _page(args, found)
    lines = [
        f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(crash.at))} {crash.app} {crash.ended} · {crash.path}"
        for crash in kept
    ]
    crashes = [{"at": crash.at, "app": crash.app, "ended": crash.ended, "report": str(crash.path)} for crash in kept]
    said = (
        "\n".join(lines)
        if lines
        else f"no {'more ' if found else ''}crash of an app on {instance.name} in the last {since}s"
    )
    return said, {"crashes": crashes, "more": more}


async def _list(instance: DeviceInstance, control: AppControl) -> tuple[str, dict[str, Any]]:
    """The apps installed, each with whether it runs and is in front, where the device's tool can say so."""
    if not isinstance(control, AppLister):
        raise ToolRefused("this device's tool cannot say which apps are installed", "unsupported")
    apps = await control.installed(instance.udid)
    probed = await control.probe(instance.udid, ()) if isinstance(control, StateProbe) else None
    running = set(probed.running.values()) if probed is not None else None
    front = probed.front_app if probed is not None else None
    listed = [
        {
            "bundle_id": app.bundle_id,
            "name": app.name,
            "version": app.version,
            "running": None if running is None else app.bundle_id in running,
            "in_front": None if front is None else front == app.bundle_id,
        }
        for app in apps
    ]
    lines = [
        " · ".join(
            part
            for part in (
                str(app["bundle_id"]),
                f"{app['name']} {app['version']}".strip(),
                "in front" if app["in_front"] else "running" if app["running"] else "",
            )
            if part
        )
        for app in listed
    ]
    return "\n".join(lines) if lines else f"no app was installed on {instance.name}", {"apps": listed}


async def _info(args: dict[str, Any], instance: DeviceInstance, control: AppControl, ctx: ToolContext) -> Result:
    bundle = _bundle(args.get("bundle_id"))
    app = await control.app_info(instance.udid, bundle)
    if app is None:
        said = f"{bundle} is not installed on {instance.name}"
        return _did(ctx, instance, said, bundle_id=bundle, installed=False, permissions=None)
    lines = [" · ".join(part for part in (bundle, f"{app.name} {app.version}".strip(), app.location) if part)]
    mark = stamp_of(app.info) if app.info is not None else None
    if app.info is None and instance.kind == "android":
        lines.append("no stamp: an app on an Android phone is never stamped")
    elif app.info is None and instance.kind == "mac":
        lines.append("no stamp: signed macOS apps are left unchanged; source details are in the build report")
    elif app.info is None:
        lines.append("no stamp: a real device's app is never stamped, and its Info.plist is not read off the device")
    elif mark is None:
        lines.append("no stamp: it was installed with build.stamp_source off, or not by sim_build_run")
    else:
        lines.append(f"stamped {described(mark)} ({SHA_KEY})")
        # Compared only where this scope builds: reading the folder's checkout is part of building it.
        if ctx.builds is not None and ctx.folder is not None and ctx.config.build_tools and ctx.shells_allowed:
            folder, notes = working_folder(args, ctx, ctx.folder)
            lines += [*notes, compared(mark, await ctx.builds.source_of(folder), folder)]
    may_use = await _may_use(instance, control, bundle) if ctx.fields else None
    return _did(
        ctx,
        instance,
        "\n".join(lines),
        bundle_id=bundle,
        installed=True,
        permissions=may_use,
        name=app.name,
        version=app.version,
        location=app.location,
        commit=None if mark is None else mark.commit,
        dirty=None if mark is None else mark.dirty,
    )


async def _may_use(instance: DeviceInstance, control: AppControl, bundle: str) -> dict[str, str] | None:
    """What the device answered for each thing the app asked to use, or None where its tool cannot say. Only for an
    answer in fields: an agent has it from ``sim_device state``, and it takes a while."""
    if not isinstance(control, StateProbe):
        return None
    probed = await control.probe(instance.udid, (bundle,))
    return {found.service: found.answer for found in probed.permissions if found.app == bundle}


def _did(ctx: ToolContext, instance: DeviceInstance, said: str, **fields: Any) -> Result:
    """An answer about an app on a device."""
    return answer(ctx, said, {"device": device_fields(instance), **fields})


async def run(args: dict[str, Any], ctx: ToolContext) -> Result:
    action = args.get("action")
    if action not in ACTIONS:
        raise ToolRefused(f"action is one of {', '.join(ACTIONS)}")
    instance = await ready_device(ctx)
    require(ctx, instance, (NEEDS[action],), f"sim_app {action}")
    control = ctx.manager.control(instance)
    if action == "launch":
        bundle, launch_args = _bundle(args.get("bundle_id")), _launch_args(args.get("args"))
        relaunch = flag_arg(args.get("relaunch"), "relaunch")
        verb = "relaunch" if relaunch else "launch"
        launching = control.launch(instance.udid, bundle, launch_args, terminate_running=relaunch)
        pid = await ctx.actions.announced(instance, ctx.caller, "app", f"{verb} {bundle}", launching)
        if pid is not None and not relaunch and instance.launched.get(bundle) == pid:
            again = "" if instance.kind == "mac" else " and is in front again"
            said = f"{bundle} was already running (pid {pid}){again}; relaunch: true starts it fresh"
            return _did(ctx, instance, said, bundle_id=bundle, pid=pid, already_running=True)
        if instance.kind == "mac":
            # A window, SDK listing and helper all belong to one process lifetime. Close them before returning,
            # rather than waiting for the old helper's process watcher to notice a relaunch.
            await ctx.manager.let_go(instance.udid)
            instance = await ready_device(ctx, reopen=instance)
        if pid is not None:
            instance.launched[bundle] = pid
        said = f"{verb}ed {bundle}" + (f" (pid {pid})" if pid else "")
        return _did(ctx, instance, said, bundle_id=bundle, pid=pid, already_running=False)
    if action == "terminate":
        bundle = _bundle(args.get("bundle_id"))
        ending = control.terminate(instance.udid, bundle)
        ended = await ctx.actions.announced(instance, ctx.caller, "app", f"quit {bundle}", ending)
        instance.launched.pop(bundle, None)
        if instance.kind == "mac":
            await ctx.manager.let_go(instance.udid)
        said = f"terminated {bundle}" if ended else f"{bundle} was not running"
        return _did(ctx, instance, said, bundle_id=bundle, was_running=bool(ended))
    if action == "install":
        app = installable(args.get("path"), ctx.roots, instance.kind)
        installing = control.install(instance.udid, str(app))
        await ctx.actions.announced(instance, ctx.caller, "app", f"install {app.name}", installing)
        return _did(ctx, instance, f"installed {app.name}", installed=app.name)
    if action == "open_url":
        url = _url(args.get("url"))
        await ctx.actions.announced(instance, ctx.caller, "app", f"open {url}", control.openurl(instance.udid, url))
        return _did(ctx, instance, f"opened {url}", url=url)
    if action == "info":
        return await _info(args, instance, control, ctx)
    if action == "list":
        said, found = await _list(instance, control)
    elif action == "crashes":
        said, found = await _crashes(args, instance)
    else:
        said, found = await _logs(args, instance, control)
    return _did(ctx, instance, said, **found)


TOOL = make_tool("sim_app", (Capability.APP_LAUNCH,), run)
