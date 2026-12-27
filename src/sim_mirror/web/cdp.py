# SPDX-License-Identifier: Apache-2.0
"""Chrome DevTools, as an Android app's WebView serves it on the device's abstract socket.

A debuggable WebView -- one its app turned on with ``WebView.setWebContentsDebuggingEnabled(true)``, as a debug build
does -- listens on ``@webview_devtools_remote_<pid>``, and Chrome on ``@chrome_devtools_remote``. SimMirror reaches the
socket through adb's own transport (`Adb.open`, ``localabstract:``) rather than a forwarded TCP port, so nothing
listens on this Mac. The socket speaks HTTP: ``/json/list`` lists its pages, and a page's WebSocket carries the
protocol.
The WebSocket client here is the least the protocol needs: a client's masked frames, text and continuation frames, and
answering a ping.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import itertools
import json
import os
import re
import struct
import time
from collections.abc import Awaitable, Callable
from typing import Any

from sim_mirror.web.page import (
    CONSOLE_MAX,
    REQUEST_TIMEOUT_S,
    ConsoleMessage,
    PageInfo,
    WebInspectorError,
    evaluated,
    listed,
    mapping,
    read_json,
)

Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]
#: Opens a connection to an abstract socket of the device, by its name.
SocketOpener = Callable[[str], Awaitable[Streams]]

#: The largest HTTP answer or WebSocket message read, in bytes.
MESSAGE_MAX = 16 * 1024 * 1024
#: The abstract sockets that serve DevTools: a WebView's, with its process id, and Chrome's.
SOCKET = re.compile(r"@((?:webview_devtools_remote_(\d+))|chrome_devtools_remote)\s*$")
OUTLINE = {"r": 255, "g": 0, "b": 255, "a": 1}


def devtools_sockets(proc_net_unix: str) -> list[tuple[str, int | None]]:
    """The DevTools sockets ``/proc/net/unix`` lists, each with the process id its name holds, without repeats."""
    found: dict[str, int | None] = {}
    for line in proc_net_unix.splitlines():
        match = SOCKET.search(line)
        if match:
            found.setdefault(match.group(1), int(match.group(2)) if match.group(2) else None)
    return list(found.items())


async def _close(writer: asyncio.StreamWriter) -> None:
    writer.close()
    with contextlib.suppress(Exception):
        await writer.wait_closed()


async def _headers(reader: asyncio.StreamReader) -> tuple[int, dict[str, str]]:
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
        raise WebInspectorError("the WebView's DevTools socket did not answer with HTTP") from exc
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ", 2)
    status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    headers = {}
    for line in lines[1:]:
        key, _, value = line.partition(":")
        if key:
            headers[key.strip().lower()] = value.strip()
    return status, headers


async def get_json(opener: SocketOpener, socket: str, path: str) -> Any:
    """GET a path of a DevTools socket and answer its JSON."""
    reader, writer = await opener(socket)
    try:
        writer.write(f"GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        status, headers = await asyncio.wait_for(_headers(reader), REQUEST_TIMEOUT_S)
        if status != 200:
            raise WebInspectorError(f"the WebView's DevTools socket answered {path} with {status}")
        length = headers.get("content-length")
        body = (
            await reader.readexactly(int(length))
            if length and length.isdigit() and int(length) <= MESSAGE_MAX
            else await asyncio.wait_for(reader.read(MESSAGE_MAX), REQUEST_TIMEOUT_S)
        )
    except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError) as exc:
        raise WebInspectorError(f"the WebView's DevTools socket stopped answering: {exc}") from exc
    finally:
        await _close(writer)
    try:
        return read_json(body)
    except ValueError as exc:
        raise WebInspectorError("the WebView's DevTools socket did not answer with JSON") from exc


class WebSocket:
    """A client's WebSocket over streams already open, text only."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer

    @classmethod
    async def connect(cls, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, path: str) -> WebSocket:
        key = base64.b64encode(os.urandom(16)).decode()
        writer.write(
            (
                f"GET {path} HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        await writer.drain()
        status, _ = await asyncio.wait_for(_headers(reader), REQUEST_TIMEOUT_S)
        if status != 101:
            raise WebInspectorError(f"the WebView's DevTools socket refused the page's WebSocket ({status})")
        return cls(reader, writer)

    async def send(self, text: str) -> None:
        payload = text.encode()
        mask = os.urandom(4)
        length = len(payload)
        if length < 126:
            head = struct.pack(">BB", 0x81, 0x80 | length)
        elif length < 1 << 16:
            head = struct.pack(">BBH", 0x81, 0x80 | 126, length)
        else:
            head = struct.pack(">BBQ", 0x81, 0x80 | 127, length)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self._writer.write(head + mask + masked)
        await self._writer.drain()

    async def _frame(self) -> tuple[int, bool, bytes]:
        first, second = await self._reader.readexactly(2)
        length = second & 0x7F
        if length == 126:
            (length,) = struct.unpack(">H", await self._reader.readexactly(2))
        elif length == 127:
            (length,) = struct.unpack(">Q", await self._reader.readexactly(8))
        if length > MESSAGE_MAX:
            raise WebInspectorError(f"the page sent a message of {length} bytes")
        mask = await self._reader.readexactly(4) if second & 0x80 else b""
        payload = await self._reader.readexactly(length)
        if mask:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        return first & 0x0F, bool(first & 0x80), payload

    async def receive(self) -> str:
        """The next text message; raises when the socket closes."""
        parts: list[bytes] = []
        while True:
            opcode, final, payload = await self._frame()
            if opcode == 0x8:
                raise WebInspectorError("the page closed its DevTools connection")
            if opcode == 0x9:
                self._writer.write(struct.pack(">BB", 0x8A, 0x80 | len(payload)) + b"\0\0\0\0" + payload)
                continue
            if opcode in (0x1, 0x0):
                parts.append(payload)
                if final:
                    return b"".join(parts).decode("utf-8", "replace")

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            self._writer.write(struct.pack(">BB", 0x88, 0x80) + b"\0\0\0\0")
        await _close(self._writer)


def page_infos(listed: Any, socket: str, pid: int | None, app: str) -> list[PageInfo]:
    """The pages a DevTools socket's ``/json/list`` answered: a WebView says whether each is visible."""
    found: list[PageInfo] = []
    for page in listed if isinstance(listed, list) else []:
        if not isinstance(page, dict) or page.get("type") not in ("page", None) or not page.get("id"):
            continue
        described: Any = {}
        with contextlib.suppress(ValueError, TypeError):
            described = read_json(page.get("description") or "{}")
        visible = isinstance(described, dict) and bool(described.get("visible")) and bool(described.get("attached"))
        found.append(
            PageInfo(
                id=f"{socket}/{page['id']}",
                app=app,
                bundle_id=app,
                pid=pid,
                title=str(page.get("title") or ""),
                url=str(page.get("url") or ""),
                active=visible,
            )
        )
    return found


class CdpPage:
    """One page, inspected through Chrome DevTools until `close`; answers and console messages are read by a task of
    its own."""

    def __init__(self, socket: WebSocket, info: PageInfo) -> None:
        self.info = info
        self._socket = socket
        self._ids = itertools.count(1)
        self._waiting: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._console: list[ConsoleMessage] = []
        self._console_on = False
        self._overlay = False
        self._ended: BaseException | None = None
        self._pumped: asyncio.Task[None] | None = None

    @classmethod
    async def open(cls, opener: SocketOpener, info: PageInfo) -> CdpPage:
        socket, _, page = info.id.rpartition("/")
        if not socket or not page:
            raise WebInspectorError(f"not a page of a DevTools socket: {info.id}")
        reader, writer = await opener(socket)
        try:
            websocket = await WebSocket.connect(reader, writer, f"/devtools/page/{page}")
        except (OSError, asyncio.IncompleteReadError, asyncio.TimeoutError) as exc:
            await _close(writer)
            raise WebInspectorError(f"the page's DevTools connection could not be opened: {exc}") from exc
        except WebInspectorError:
            await _close(writer)
            raise
        opened = cls(websocket, info)
        opened._pumped = asyncio.ensure_future(opened._pump())
        return opened

    @property
    def alive(self) -> bool:
        """Whether the page still answers: its connection has not ended."""
        return self._ended is None

    async def _pump(self) -> None:
        try:
            while True:
                with contextlib.suppress(ValueError):
                    message = read_json(await self._socket.receive())
                    if isinstance(message, dict):
                        self._heard(message)
        except (asyncio.IncompleteReadError, OSError, WebInspectorError) as exc:
            self._ended = exc
            for waiting in self._waiting.values():
                with contextlib.suppress(asyncio.InvalidStateError):
                    waiting.set_exception(WebInspectorError(f"the page's DevTools connection ended: {exc}"))

    def _heard(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        params = mapping(message.get("params"))
        if method == "Runtime.consoleAPICalled":
            args = listed(params.get("args"))
            text = " ".join(
                str(arg.get("value") if "value" in arg else arg.get("description", ""))
                for arg in args
                if isinstance(arg, dict)
            )
            at = params.get("timestamp")
            self._log(str(params.get("type") or "log"), text, at / 1000 if isinstance(at, int | float) else None)
        elif method == "Runtime.exceptionThrown":
            details = mapping(params.get("exceptionDetails"))
            exception = mapping(details.get("exception"))
            at = params.get("timestamp")
            text = str(exception.get("description") or details.get("text") or "an exception")
            self._log("error", text, at / 1000 if isinstance(at, int | float) else None)
        number = message.get("id")
        waiting = self._waiting.pop(number, None) if isinstance(number, int) else None
        if waiting is not None and not waiting.done():
            waiting.set_result(message)

    def _log(self, level: str, text: str, at: float | None) -> None:
        self._console.append(
            ConsoleMessage(level={"warning": "warning"}.get(level, level), text=text[:1000], at=at, heard=time.time())
        )
        del self._console[:-CONSOLE_MAX]

    async def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        if self._ended is not None:
            raise WebInspectorError(f"the page's DevTools connection ended: {self._ended}")
        number = next(self._ids)
        answer: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._waiting[number] = answer
        try:
            await self._socket.send(json.dumps({"id": number, "method": method, "params": params or {}}))
            received = await asyncio.wait_for(answer, REQUEST_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise WebInspectorError(f"the page did not answer {method} within {REQUEST_TIMEOUT_S:g}s") from None
        except OSError as exc:
            raise WebInspectorError(f"the page's DevTools connection ended: {exc}") from exc
        finally:
            self._waiting.pop(number, None)
        error = received.get("error")
        if isinstance(error, dict):
            raise WebInspectorError(f"the page refused {method}: {error.get('message') or error}")
        return received.get("result")

    async def evaluate(self, expression: str) -> Any:
        return evaluated(
            await self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True, "silent": True})
        )

    async def highlight(self, x: float, y: float, width: float, height: float) -> None:
        if not self._overlay:
            await self.call("DOM.enable")
            await self.call("Overlay.enable")
            self._overlay = True
        rect = {"x": round(x), "y": round(y), "width": round(width), "height": round(height)}
        await self.call("Overlay.highlightRect", {**rect, "color": OUTLINE})

    async def hide(self) -> None:
        await self.call("Overlay.hideHighlight")

    async def console(self) -> list[ConsoleMessage]:
        """The messages the page logged: Chrome replays what it kept when the runtime is enabled."""
        if not self._console_on:
            await self.call("Runtime.enable")
            self._console_on = True
        return list(self._console)

    async def close(self) -> None:
        if self._pumped is not None:
            self._pumped.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._pumped
        await self._socket.close()
