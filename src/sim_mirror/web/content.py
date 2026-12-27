# SPDX-License-Identifier: Apache-2.0
"""The web content of a device's apps: which pages can be inspected, opening one, and where it is on the screen.

Each kind of device is reached its own way. A simulator's pages come from WebKit's inspector on the socket its launchd
names (``RWI_LISTEN_SOCKET``, `wir`); an Android device's from the DevTools socket of each debuggable WebView, through
adb (`cdp`). A real iPhone and a macOS app are refused, saying why and what to use instead: a real iPhone's inspector is
reached through Apple's device services, which SimMirror does not speak, and a macOS app's through an XPC service.

Only pages an app marks inspectable are there at all, so an app whose web view is not has no page: what the app must set
is said (`NOT_INSPECTABLE`).

Where a page is on the screen is found once and kept, for each page, until its viewport or the interface changes
(`geometry`). The console of a page is watched from the first time it is asked for -- WebKit keeps no messages for an
inspector that was not attached -- until the device ends, the page goes or another page's console is asked for.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sim_mirror.connectors.base import ScreenSource
from sim_mirror.perception.orientation import Interface
from sim_mirror.platform.adb import Adb, AdbError
from sim_mirror.platform.simctl import Simctl, SimctlError
from sim_mirror.web import scripts
from sim_mirror.web.cdp import CdpPage, devtools_sockets, get_json, page_infos
from sim_mirror.web.geometry import Layout, Viewport, calibrate
from sim_mirror.web.page import ConsoleMessage, PageInfo, WebInspectorError, WebPage, read_json, sound
from sim_mirror.web.wir import Opener, WirConnection, WirPage, open_unix

#: How long where a page is found is kept, while its viewport and interface stay as they were: a device turned by hand
#: to the other side keeps both.
LAYOUT_KEPT_S = 60.0
#: The kinds of device whose web content SimMirror reads.
WEB_KINDS = ("simulator", "android")
#: How long a page that was not found on the screen, of an app that shows several, is not looked for again: finding one
#: draws on the screen, and a page behind another would have it drawn on every read.
MISSED_KEPT_S = 3.0
#: The longest answer a script may give, in characters: many times what the most elements asked for take.
ANSWER_MAX = 2_000_000
#: How an app's pages are opened to inspection: the one text for it, said wherever a page cannot be read.
TEST_BUILD = (
    "A web view is inspectable only when its app says so, in a debug build: on iOS 16.4 and later set "
    "`webView.isInspectable = true` on each WKWebView (before iOS 16.4, any debug build's is); on Android call "
    "`WebView.setWebContentsDebuggingEnabled(true)` before the WebView is made. Rebuild, launch, and call again"
)
#: Said when a device has no inspectable page.
NOT_INSPECTABLE = f"no app on this device has web content that can be inspected. {TEST_BUILD}"
#: Why each kind of device without an inspector SimMirror speaks is refused, and what to use instead.
UNREACHED = {
    "physical": (
        "a real iPhone's web content is not read by SimMirror yet: its inspector is reached through Apple's device "
        "services (com.apple.webinspector), which SimMirror does not speak. Inspect it with Safari's Develop menu, or "
        "run the app on a simulator"
    ),
    "mac": (
        "a macOS app's web content is not read through its inspector: it is reached over an XPC service rather than a "
        "socket. Use the debug web bridge (sdk/web), whose hierarchy sim_snapshot merges, or Safari's Develop menu"
    ),
}

SimctlFor = Callable[[str], Simctl]
SerialFor = Callable[[str], Awaitable[str]]


def parsed(value: Any) -> Any:
    """A script's answer: the JSON text it returned, read."""
    if not isinstance(value, str):
        raise WebInspectorError("the page's script answered nothing SimMirror could read")
    if len(value) > ANSWER_MAX:
        raise WebInspectorError(f"the page's script answered {len(value)} characters, more than SimMirror reads")
    try:
        answer = read_json(value)
    except ValueError as exc:
        raise WebInspectorError("the page's script answered text that is not JSON") from exc
    if not sound(answer):
        raise WebInspectorError("the page's script answered numbers or a nesting no page has")
    return answer


@dataclass(frozen=True)
class Device:
    """What the web content of one device is reached with."""

    udid: str
    kind: str
    developer_dir: str = ""


@dataclass
class _Watch:
    page: WebPage
    started: float


class _Borrowed:
    """A page a console watch holds open, lent to one call: closing it leaves it open for the watch. WebKit answers
    one inspector per page, so a call made while a page is watched speaks through the watch's connection."""

    def __init__(self, page: WebPage) -> None:
        self._page = page
        self.info = page.info

    @property
    def alive(self) -> bool:
        return self._page.alive

    async def evaluate(self, expression: str) -> Any:
        return await self._page.evaluate(expression)

    async def highlight(self, x: float, y: float, width: float, height: float) -> None:
        await self._page.highlight(x, y, width, height)

    async def hide(self) -> None:
        await self._page.hide()

    async def console(self) -> list[ConsoleMessage]:
        return await self._page.console()

    async def close(self) -> None:
        return None


@dataclass
class WebContent:
    """The web content of every device: pages, and the layouts and console watches kept for them."""

    simctl_for: SimctlFor
    adb: Adb | None = None
    serial_for: SerialFor | None = None
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    layouts: dict[tuple[str, str], tuple[tuple[Any, ...], float, Layout]] = field(default_factory=dict)
    #: Pages that were not found on the screen, with when and why, for `MISSED_KEPT_S`.
    missed: dict[tuple[str, str], tuple[tuple[Any, ...], float, WebInspectorError]] = field(default_factory=dict)
    #: Each simulator's inspector socket, asked of simctl once while the device runs.
    sockets: dict[str, str] = field(default_factory=dict)
    watches: dict[str, _Watch] = field(default_factory=dict)
    #: Pages of devices that ended, still being let go.
    closing: set[asyncio.Task[None]] = field(default_factory=set)
    #: Opens a simulator's inspector socket, by its path.
    wir_opener: Opener = open_unix

    # -- finding pages ----------------------------------------------------------------------------------------------

    async def _socket(self, device: Device) -> str:
        known = self.sockets.get(device.udid)
        if known is not None:
            return known
        try:
            socket = await self.simctl_for(device.developer_dir).getenv(device.udid, "RWI_LISTEN_SOCKET")
        except SimctlError as exc:
            raise WebInspectorError(f"the simulator's web inspector could not be found: {exc}") from exc
        if not socket:
            raise WebInspectorError("the simulator names no web inspector socket: it may still be booting")
        self.sockets[device.udid] = socket
        return socket

    async def _android(self, device: Device) -> tuple[Adb, str]:
        if self.adb is None or self.serial_for is None:
            raise WebInspectorError("Android devices are not reached by this SimMirror")
        try:
            return self.adb, await self.serial_for(device.udid)
        except AdbError as exc:
            raise WebInspectorError(str(exc)) from exc

    def _opener(self, adb: Adb, serial: str) -> Callable[[str], Awaitable[Any]]:
        async def opener(socket: str) -> Any:
            try:
                return await adb.open(serial, f"localabstract:{socket}")
            except AdbError as exc:
                raise WebInspectorError(f"the WebView's DevTools socket could not be opened: {exc}") from exc

        return opener

    async def _connect(self, device: Device) -> WirConnection:
        """A connection to a simulator's inspector; a socket that is gone -- the simulator was booted again -- is
        asked for again, once."""
        try:
            return await WirConnection.open(await self._socket(device), opener=self.wir_opener)
        except WebInspectorError:
            if self.sockets.pop(device.udid, None) is None:
                raise
            return await WirConnection.open(await self._socket(device), opener=self.wir_opener)

    async def pages(self, device: Device) -> list[PageInfo]:
        """Every inspectable page on the device, those of the app in front first."""
        if device.kind in UNREACHED:
            raise WebInspectorError(UNREACHED[device.kind])
        if device.kind == "android":
            return await self._android_pages(device)
        connection = await self._connect(device)
        try:
            return await connection.pages()
        finally:
            await connection.close()

    async def _android_pages(self, device: Device) -> list[PageInfo]:
        adb, serial = await self._android(device)
        try:
            listing = await adb.run(serial, ["cat", "/proc/net/unix"])
        except AdbError as exc:
            raise WebInspectorError(f"the device's sockets could not be listed: {exc}") from exc
        opener = self._opener(adb, serial)
        found: list[PageInfo] = []
        for socket, pid in devtools_sockets(listing):
            app = socket
            if pid is not None:
                with contextlib.suppress(AdbError):
                    app = (await adb.run(serial, ["cat", f"/proc/{pid}/cmdline"])).split("\0")[0].strip() or socket
            with contextlib.suppress(WebInspectorError):
                found.extend(page_infos(await get_json(opener, socket, "/json/list"), socket, pid, app))
        return sorted(found, key=lambda page: not page.active)

    @staticmethod
    def choose(pages: list[PageInfo], wanted: str | None) -> PageInfo:
        """The page asked for -- by its id, or its app's name, bundle id or pid -- else the app in front's first."""
        if not pages:
            raise WebInspectorError(NOT_INSPECTABLE)
        if wanted:
            for page in pages:
                if wanted in (page.id, page.app, page.bundle_id, str(page.pid)):
                    return page
            listed = "; ".join(page.line() for page in pages[:8])
            raise WebInspectorError(f"no inspectable page is {wanted!r}: {listed}")
        return pages[0]

    async def open(self, device: Device, wanted: str | None = None) -> WebPage:
        """A page of the device -- the one asked for, else the app in front's first -- open until it is closed."""
        pages = await self.pages(device)
        info = self.choose(pages, wanted)
        watch = self.watches.get(device.udid)
        if watch is not None and watch.page.alive and watch.page.info.id == info.id:
            return _Borrowed(watch.page)
        if device.kind == "android":
            adb, serial = await self._android(device)
            return await CdpPage.open(self._opener(adb, serial), info)
        connection = await self._connect(device)
        try:
            return await WirPage(connection, info).start()
        except BaseException:
            await connection.close()
            raise

    # -- reading ----------------------------------------------------------------------------------------------------

    async def run(self, page: WebPage, script: str, argument: dict[str, Any] | None = None) -> Any:
        """One of SimMirror's scripts (`scripts`), run in the page, and what it answered."""
        return parsed(await page.evaluate(scripts.call(script, argument)))

    async def layout(
        self,
        device: Device,
        page: WebPage,
        viewport: Viewport,
        source: ScreenSource,
        interface: Interface,
        *,
        beside: tuple[str, ...] = (),
    ) -> Layout:
        """Where the page's viewport is in the interface: kept from the last time, while its viewport and the
        interface are as they were. One of several pages shown -- `beside` names the others -- that was not found is
        not looked for again for a moment, unless which are shown changed."""
        key = Layout.key(viewport, interface)
        kept = self.layouts.get((device.udid, page.info.id))
        if kept is not None and kept[0] == key and self.clock() - kept[1] < LAYOUT_KEPT_S:
            return kept[2]
        miss = self.missed.pop((device.udid, page.info.id), None)
        if beside and miss is not None and miss[0] == (key, beside) and self.clock() - miss[1] < MISSED_KEPT_S:
            self.missed[(device.udid, page.info.id)] = miss
            raise miss[2]
        try:
            found = await calibrate(page, viewport, source, interface, sleep=self.sleep)
        except WebInspectorError as exc:
            self.missed[(device.udid, page.info.id)] = ((key, beside), self.clock(), exc)
            raise
        self.layouts[(device.udid, page.info.id)] = (key, self.clock(), found)
        return found

    def moved(self, udid: str) -> None:
        """The device was turned: where its pages are is found again."""
        self._lose(udid)

    def _lose(self, udid: str) -> None:
        kept: dict[tuple[str, str], Any]
        for kept in (self.layouts, self.missed):
            for key in [key for key in kept if key[0] == udid]:
                del kept[key]

    async def console(self, device: Device, wanted: str | None) -> tuple[PageInfo, list[ConsoleMessage], float, bool]:
        """The console of a page: its messages, when they have been watched since, and whether the watch started now.

        A watch is kept only while its page is still listed: an app relaunched leaves its old page's connection open
        but silent, so its console is watched again on the page it has now."""
        watch = self.watches.get(device.udid)
        if watch is not None and watch.page.alive and (wanted is None or wanted == watch.page.info.id):
            try:
                listed = {page.id for page in await self.pages(device)}
            except WebInspectorError:
                listed = set()
            if watch.page.info.id in listed:
                return watch.page.info, await watch.page.console(), watch.started, False
        if watch is not None:
            await self._end_watch(device.udid)
        page = await self.open(device, wanted)
        try:
            messages = await page.console()
        except BaseException:
            await page.close()
            raise
        self.watches[device.udid] = _Watch(page, self.clock())
        return page.info, messages, self.watches[device.udid].started, True

    async def _end_watch(self, udid: str) -> None:
        watch = self.watches.pop(udid, None)
        if watch is not None:
            with contextlib.suppress(Exception):
                await watch.page.close()

    def forget(self, udid: str) -> None:
        """The device ended: what was kept for it goes, and its console stops being watched."""
        self._lose(udid)
        self.sockets.pop(udid, None)
        watch = self.watches.pop(udid, None)
        if watch is not None:
            with contextlib.suppress(RuntimeError):
                task = asyncio.get_running_loop().create_task(watch.page.close())
                self.closing.add(task)
                task.add_done_callback(self.closing.discard)

    async def close(self) -> None:
        for udid in list(self.watches):
            await self._end_watch(udid)
        self.layouts.clear()
        self.missed.clear()
