# SPDX-License-Identifier: Apache-2.0
"""WebKit's remote inspector, as a booted iOS simulator serves it on its ``webinspectord_sim`` socket.

The socket speaks binary property lists, each framed by its length as four big-endian bytes, holding a
``__selector`` and its ``__argument``: the RPC Safari's Web Inspector speaks. A client says who it is, asks for the
applications with web content, asks each for its listing of pages, and sets up a socket to one page; the inspector
protocol's JSON then travels inside ``_rpc_forwardSocketData:`` and ``_rpc_applicationSentData:``. A page of iOS 13
and later is a target: commands are sent to it wrapped in ``Target.sendMessageToTarget`` and its answers come back in
``Target.dispatchMessageFromTarget``.

Only pages a debug build marks inspectable are listed -- ``WKWebView.isInspectable`` on iOS 16.4 and later -- so an
app whose web view is not has no listing at all. Nothing here pauses a page or keeps it attached after `close`.
"""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import plistlib
import struct
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sim_mirror.web.page import (
    CONSOLE_MAX,
    REQUEST_TIMEOUT_S,
    ConsoleMessage,
    PageInfo,
    WebInspectorError,
    evaluated,
    mapping,
    read_json,
)

_LENGTH = struct.Struct(">I")
#: The largest message the inspector may send, in bytes: a listing with every app's icon fits many times over.
MESSAGE_MAX = 64 * 1024 * 1024
#: How long a page is given to say which target it is after a socket is set up, in seconds.
TARGET_WAIT_S = 1.0
#: The outline's colour: a magenta no page is likely to be filled with, found again in a screenshot (`geometry`).
OUTLINE = {"r": 255, "g": 0, "b": 255, "a": 1}

Opener = Callable[[str], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]]


async def open_unix(path: str) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    try:
        return await asyncio.wait_for(asyncio.open_unix_connection(path, limit=MESSAGE_MAX), REQUEST_TIMEOUT_S)
    except (OSError, asyncio.TimeoutError) as exc:
        raise WebInspectorError(f"the simulator's web inspector could not be reached: {exc}") from exc


def encode(selector: str, argument: dict[str, Any]) -> bytes:
    body = plistlib.dumps({"__selector": selector, "__argument": argument}, fmt=plistlib.FMT_BINARY)
    return _LENGTH.pack(len(body)) + body


async def read_message(reader: asyncio.StreamReader) -> tuple[str, dict[str, Any]]:
    """One message: its selector and its argument."""
    (length,) = _LENGTH.unpack(await reader.readexactly(_LENGTH.size))
    if length > MESSAGE_MAX:
        raise WebInspectorError(f"the web inspector sent a message of {length} bytes")
    try:
        message = plistlib.loads(await reader.readexactly(length))
    except (plistlib.InvalidFileException, ValueError) as exc:
        raise WebInspectorError("the web inspector sent a message that is not a property list") from exc
    if not isinstance(message, dict):
        raise WebInspectorError("the web inspector sent a message that is not a dictionary")
    argument = message.get("__argument")
    return str(message.get("__selector", "")), argument if isinstance(argument, dict) else {}


def json_object(raw: object) -> dict[str, Any] | None:
    """The JSON object `raw` holds, or None when it holds anything else."""
    if not isinstance(raw, bytes | str):
        return None
    try:
        value = read_json(raw)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _pid(identifier: str) -> int | None:
    head, _, tail = identifier.partition(":")
    return int(tail) if head == "PID" and tail.isdigit() else None


class WirConnection:
    """One connection to a simulator's web inspector: the applications it lists, and the pages each has."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer
        self.id = str(uuid.uuid4()).upper()
        self.apps: dict[str, dict[str, Any]] = {}
        #: Whether the inspector has said which apps it knows, even none.
        self.listed = False
        self.listings: dict[str, dict[str, Any]] = {}
        #: What a set-up page socket was sent, by its sender key.
        self.inbox: dict[str, asyncio.Queue[dict[str, Any]]] = {}
        self._listened: asyncio.Task[None] | None = None
        self._failed: BaseException | None = None
        self._changed = asyncio.Event()

    @property
    def alive(self) -> bool:
        """Whether the inspector is still connected."""
        return self._failed is None and not self._writer.is_closing()

    @classmethod
    async def open(cls, path: str, *, opener: Opener = open_unix) -> WirConnection:
        reader, writer = await opener(path)
        connection = cls(reader, writer)
        connection._listened = asyncio.ensure_future(connection._listen())
        await connection.send("_rpc_reportIdentifier:", {})
        return connection

    async def send(self, selector: str, argument: dict[str, Any]) -> None:
        self._writer.write(encode(selector, {"WIRConnectionIdentifierKey": self.id, **argument}))
        try:
            await self._writer.drain()
        except OSError as exc:
            raise WebInspectorError(f"the web inspector stopped listening: {exc}") from exc

    async def _listen(self) -> None:
        try:
            while True:
                selector, argument = await read_message(self._reader)
                self._heard(selector, argument)
        except (asyncio.IncompleteReadError, OSError, WebInspectorError) as exc:
            self._failed = exc
            self._changed.set()

    def _heard(self, selector: str, argument: dict[str, Any]) -> None:
        if selector == "_rpc_reportConnectedApplicationList:":
            self.listed = True
            apps = argument.get("WIRApplicationDictionaryKey")
            self.apps = (
                {key: value for key, value in apps.items() if isinstance(value, dict)} if isinstance(apps, dict) else {}
            )
        elif selector in ("_rpc_applicationConnected:", "_rpc_applicationUpdated:"):
            key = argument.get("WIRApplicationIdentifierKey")
            if isinstance(key, str):
                self.apps[key] = argument
        elif selector == "_rpc_applicationDisconnected:":
            self.apps.pop(str(argument.get("WIRApplicationIdentifierKey")), None)
        elif selector == "_rpc_applicationSentListing:":
            key, listing = argument.get("WIRApplicationIdentifierKey"), argument.get("WIRListingKey")
            if isinstance(key, str):
                self.listings[key] = listing if isinstance(listing, dict) else {}
        elif selector == "_rpc_applicationSentData:":
            queue = self.inbox.get(str(argument.get("WIRDestinationKey")))
            message = json_object(argument.get("WIRMessageDataKey"))
            if queue is not None and message is not None:
                queue.put_nowait(message)
        self._changed.set()

    async def _until(self, done: Callable[[], bool], within: float) -> bool:
        loop = asyncio.get_running_loop()
        end = loop.time() + within
        while not done():
            if self._failed is not None:
                raise WebInspectorError(f"the web inspector closed the connection: {self._failed or 'it ended'}")
            left = end - loop.time()
            if left <= 0:
                return False
            self._changed.clear()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._changed.wait(), left)
        return True

    async def pages(self, *, within: float = REQUEST_TIMEOUT_S) -> list[PageInfo]:
        """Every inspectable page of every app the inspector knows, in front first."""
        await self.send("_rpc_getConnectedApplications:", {})
        await self._until(lambda: self.listed, within)
        wanted = [key for key, app in self.apps.items() if app.get("WIRIsApplicationProxyKey") is not True]
        for key in wanted:
            await self.send("_rpc_forwardGetListing:", {"WIRApplicationIdentifierKey": key})
        await self._until(lambda: all(key in self.listings for key in wanted), within)
        found: list[PageInfo] = []
        for key in wanted:
            app = self.apps.get(key, {})
            for page in (self.listings.get(key) or {}).values():
                if not isinstance(page, dict) or page.get("WIRTypeKey") not in (None, "WIRTypeWebPage", "WIRTypeWeb"):
                    continue
                found.append(
                    PageInfo(
                        id=f"{key}/{page.get('WIRPageIdentifierKey')}",
                        app=str(app.get("WIRApplicationNameKey") or key),
                        bundle_id=str(app.get("WIRApplicationBundleIdentifierKey") or ""),
                        pid=_pid(key),
                        title=str(page.get("WIRTitleKey") or ""),
                        url=str(page.get("WIRURLKey") or ""),
                        active=bool(app.get("WIRIsApplicationActiveKey")),
                    )
                )
        return sorted(found, key=lambda page: not page.active)

    async def close(self) -> None:
        if self._listened is not None:
            self._listened.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._listened
        self._writer.close()
        with contextlib.suppress(Exception):
            await self._writer.wait_closed()


class WirPage:
    """One page of an app, inspected over a `WirConnection` until `close`: its answers and console messages are read
    as they come, by a task of its own."""

    def __init__(self, connection: WirConnection, info: PageInfo) -> None:
        self.info = info
        self._connection = connection
        app, _, page = info.id.rpartition("/")
        if not app or not page.isdigit():
            raise WebInspectorError(f"not a page of this inspector: {info.id}")
        self._sender = str(uuid.uuid4()).upper()
        self._keys: dict[str, object] = {
            "WIRApplicationIdentifierKey": app,
            "WIRPageIdentifierKey": int(page),
            "WIRSenderKey": self._sender,
        }
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        connection.inbox[self._sender] = self._queue
        self._target: str | None = None
        self._targeted = asyncio.Event()
        self._ids = itertools.count(1)
        self._waiting: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._console: list[ConsoleMessage] = []
        self._console_on = False
        self._pumped: asyncio.Task[None] | None = None

    @property
    def alive(self) -> bool:
        """Whether the page still answers: its connection has not ended."""
        return self._connection.alive

    async def start(self) -> WirPage:
        self._pumped = asyncio.ensure_future(self._pump())
        await self._connection.send(
            "_rpc_forwardSocketSetup:",
            {**self._keys, "WIRAutomaticallyPause": False, "WIRMessageDataTypeChunkSupportedKey": 0},
        )
        # A page of iOS 13 and later says which target it is at once; an older one never does, and is spoken to
        # directly.
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._targeted.wait(), TARGET_WAIT_S)
        return self

    async def _pump(self) -> None:
        while True:
            self._heard(await self._queue.get())

    def _heard(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        params = mapping(message.get("params"))
        if method == "Target.targetCreated":
            info = mapping(params.get("targetInfo"))
            if info.get("type") == "page" and self._target is None:
                self._target = str(info.get("targetId"))
                self._targeted.set()
            return
        if method == "Target.dispatchMessageFromTarget":
            inner = json_object(params.get("message"))
            if inner is not None:
                self._heard(inner)
            return
        if method == "Console.messageAdded":
            self._heard_console(params)
            return
        number = message.get("id")
        waiting = self._waiting.pop(number, None) if isinstance(number, int) else None
        if waiting is not None and not waiting.done():
            waiting.set_result(message)

    def _heard_console(self, params: dict[str, Any]) -> None:
        said = mapping(params.get("message"))
        at = said.get("timestamp")
        self._console.append(
            ConsoleMessage(
                level=str(said.get("level") or "log"),
                text=str(said.get("text") or "")[:1000],
                at=float(at) if isinstance(at, int | float) and at > 1e9 else None,
                source=str(said.get("source") or ""),
                heard=time.time(),
            )
        )
        del self._console[:-CONSOLE_MAX]

    async def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        """Send one inspector command to the page and answer its result."""
        number = next(self._ids)
        message = json.dumps({"id": number, "method": method, "params": params or {}})
        if self._target is not None:
            message = json.dumps(
                {
                    "id": number + 1_000_000,
                    "method": "Target.sendMessageToTarget",
                    "params": {"targetId": self._target, "message": message},
                }
            )
        answer: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._waiting[number] = answer
        try:
            await self._connection.send("_rpc_forwardSocketData:", {**self._keys, "WIRSocketDataKey": message.encode()})
            received = await asyncio.wait_for(answer, REQUEST_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise WebInspectorError(f"the page did not answer {method} within {REQUEST_TIMEOUT_S:g}s") from None
        finally:
            self._waiting.pop(number, None)
        error = received.get("error")
        if isinstance(error, dict):
            raise WebInspectorError(f"the page refused {method}: {error.get('message') or error}")
        return received.get("result")

    async def evaluate(self, expression: str) -> Any:
        return evaluated(
            await self.call(
                "Runtime.evaluate",
                {"expression": expression, "returnByValue": True, "doNotPauseOnExceptionsAndMuteConsole": True},
            )
        )

    async def highlight(self, x: float, y: float, width: float, height: float) -> None:
        rect = {"x": round(x), "y": round(y), "width": round(width), "height": round(height)}
        await self.call("DOM.highlightRect", {**rect, "color": OUTLINE, "usePageCoordinates": False})

    async def hide(self) -> None:
        await self.call("DOM.hideHighlight")

    async def console(self) -> list[ConsoleMessage]:
        """The messages logged since the console was first asked for on this page: WebKit keeps none for an
        inspector that was not attached when they were logged."""
        if not self._console_on:
            await self.call("Console.enable")
            self._console_on = True
        return list(self._console)

    async def close(self) -> None:
        if self._console_on and self.alive:
            with contextlib.suppress(WebInspectorError):
                await self.call("Console.disable")
        if self.alive:
            with contextlib.suppress(WebInspectorError):
                await self._connection.send("_rpc_forwardDidClose:", self._keys)
        self._connection.inbox.pop(self._sender, None)
        if self._pumped is not None:
            self._pumped.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pumped
        await self._connection.close()
