# SPDX-License-Identifier: Apache-2.0
"""A page's console, as a step timeline reads it (`core.timeline.WebConsole`).

`sim_web console` watches a page's console from the first time it is asked for (`content.WebContent.console`); a
timeline asked of `sim_act` or `sim_motion` starts that watch on the page of the app in front before the steps play,
so what the page logs while they play is there. Either way the device's ``web_console`` is set to a `WatchedConsole`,
which gives the watched page's messages between two times, each placed by the inspector's own time where it says one
and otherwise by when SimMirror heard it. A device with no inspectable page in front is left without one: its timeline
says nothing of a console.
"""

from __future__ import annotations

from dataclasses import dataclass

from sim_mirror.core.instance import DeviceInstance
from sim_mirror.web.content import WEB_KINDS, Device, WebContent
from sim_mirror.web.page import WebInspectorError


@dataclass
class WatchedConsole:
    """The console of the page a device's watch holds, as `core.timeline.WebConsole` reads one."""

    content: WebContent
    udid: str

    async def lines(self, since: float, until: float) -> list[tuple[float, str]]:
        watch = self.content.watches.get(self.udid)
        if watch is None or not watch.page.alive:
            return []
        found: list[tuple[float, str]] = []
        for message in await watch.page.console():
            when = message.when
            if when is not None and since <= when <= until:
                found.append((when, f"{message.level}: {message.text}"))
        return found


def watched(content: WebContent, instance: DeviceInstance) -> None:
    """Say a device's console is watched: its timeline reads it."""
    if not isinstance(instance.web_console, WatchedConsole) or instance.web_console.content is not content:
        instance.web_console = WatchedConsole(content, instance.udid)


async def watch_console(content: WebContent | None, instance: DeviceInstance) -> str | None:
    """Watch the console of the page in front of a device, for a timeline, unless one is watched already; answers why
    none is, or None when one is."""
    if content is None or instance.kind not in WEB_KINDS:
        return "no web content is read on this device"
    watch = content.watches.get(instance.udid)
    if watch is None or not watch.page.alive:
        try:
            await content.console(Device(instance.udid, instance.kind, instance.developer_dir), None)
        except WebInspectorError as exc:
            return str(exc)
    watched(content, instance)
    return None
