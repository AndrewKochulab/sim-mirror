# SPDX-License-Identifier: Apache-2.0
"""Web inspectors made up for tests: WebKit's remote inspector as a simulator serves it (`FakeWir`), a WebView's
DevTools socket (`FakeDevTools`), and pictures of a screen with the outline square drawn on it (`square_shot`).

Each speaks its wire format over in-memory streams, so `sim_mirror.web` is tested end to end without a simulator, a
device or a socket on this Mac. A page's answers come from `FakePageScript`: what each method answers, and what
``Runtime.evaluate`` gives for an expression. `CannedWeb` stands in for every device's web content at once, for what
reads pages rather than what reaches them.
"""

from __future__ import annotations

import asyncio
import json
import plistlib
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from PIL import Image, ImageDraw

from sim_mirror.connectors.base import Crop, ScreenSource, Shot
from sim_mirror.perception.orientation import Interface
from sim_mirror.web import frames, scripts
from sim_mirror.web.content import Device, WebContent
from sim_mirror.web.geometry import Layout, Viewport
from sim_mirror.web.page import ConsoleMessage, PageInfo, WebPage
from sim_mirror.web.wir import encode

Answer = dict[str, Any]


class FakeWriter:
    """A stream writer whose bytes go to `heard`, and that can be made to fail."""

    def __init__(self, heard: Callable[[bytes], None]) -> None:
        self._heard = heard
        self.closed = False
        #: Raised by the next drain, once.
        self.drain_error: Exception | None = None

    def write(self, data: bytes) -> None:
        if not self.closed:
            self._heard(data)

    async def drain(self) -> None:
        error, self.drain_error = self.drain_error, None
        if error is not None:
            raise error

    def close(self) -> None:
        self.closed = True

    def is_closing(self) -> bool:
        return self.closed

    async def wait_closed(self) -> None:
        return None


@dataclass
class FakePageScript:
    """How a made-up page answers: each method's result -- or an `Answer` with ``error`` -- and each evaluation."""

    #: What ``Runtime.evaluate`` answers for an expression: a value, given back as the page would.
    evaluate: Callable[[str], Any] = lambda expression: None
    #: Methods that answer an error, by name.
    refused: dict[str, str] = field(default_factory=dict)
    #: Methods the page never answers.
    silent: set[str] = field(default_factory=set)
    #: An evaluation that throws, as WebKit says it (``wasThrown``) or Chrome does (``exceptionDetails``).
    throws: str | None = None
    #: Every method asked, in order, with its parameters.
    asked: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def answer(self, method: str, params: dict[str, Any], *, chrome: bool) -> Answer | None:
        self.asked.append((method, params))
        if method in self.silent:
            return None
        if method in self.refused:
            return {"error": {"message": self.refused[method]}}
        if method == "Runtime.evaluate":
            if self.throws is not None:
                if chrome:
                    return {"result": {"result": {"description": self.throws}, "exceptionDetails": {"text": "x"}}}
                return {"result": {"result": {"description": self.throws}, "wasThrown": True}}
            return {"result": {"result": {"type": "string", "value": self.evaluate(str(params.get("expression")))}}}
        return {"result": {}}


class FakeWir:
    """A simulator's web inspector: apps, their listings of pages, and pages that answer as `script` says.

    ``apps`` maps an application identifier (``PID:<n>``) to its dictionary, ``listings`` an identifier to its pages
    keyed by page id. A page is a target (iOS 13 and later) unless ``targets`` is False. ``console`` is what a page
    logs as its console is enabled."""

    def __init__(
        self,
        apps: dict[str, dict[str, Any]] | None = None,
        listings: dict[str, dict[str, Any]] | None = None,
        *,
        script: FakePageScript | None = None,
        targets: bool = True,
        console: list[dict[str, Any]] | None = None,
    ) -> None:
        self.apps = apps if apps is not None else {}
        self.listings = listings if listings is not None else {}
        self.script = script or FakePageScript()
        self.targets = targets
        self.console = console or []
        #: Every selector the inspector was sent, in order, with its argument.
        self.sent: list[tuple[str, dict[str, Any]]] = []
        #: Each path opened.
        self.opened: list[str] = []
        #: Whether the inspector answers the list of applications at all.
        self.answers_apps = True
        self.writers: list[FakeWriter] = []
        self._readers: list[asyncio.StreamReader] = []

    async def opener(self, path: str) -> tuple[asyncio.StreamReader, Any]:
        self.opened.append(path)
        reader = asyncio.StreamReader()
        buffer = bytearray()

        def heard(data: bytes) -> None:
            buffer.extend(data)
            while len(buffer) >= 4:
                (length,) = struct.unpack(">I", bytes(buffer[:4]))
                if len(buffer) < 4 + length:
                    return
                body = bytes(buffer[4 : 4 + length])
                del buffer[: 4 + length]
                message = plistlib.loads(body)
                self._heard(reader, message["__selector"], message["__argument"])

        writer = FakeWriter(heard)
        self.writers.append(writer)
        self._readers.append(reader)
        return reader, writer

    def end(self) -> None:
        """The inspector closes every connection."""
        for reader in self._readers:
            reader.feed_eof()

    @staticmethod
    def tell(reader: asyncio.StreamReader, selector: str, argument: dict[str, Any]) -> None:
        if not reader.at_eof():
            reader.feed_data(encode(selector, argument))

    def _heard(self, reader: asyncio.StreamReader, selector: str, argument: dict[str, Any]) -> None:
        self.sent.append((selector, argument))
        if selector == "_rpc_getConnectedApplications:" and self.answers_apps:
            self.tell(reader, "_rpc_reportConnectedApplicationList:", {"WIRApplicationDictionaryKey": self.apps})
        elif selector == "_rpc_forwardGetListing:":
            key = argument["WIRApplicationIdentifierKey"]
            self.tell(
                reader,
                "_rpc_applicationSentListing:",
                {"WIRApplicationIdentifierKey": key, "WIRListingKey": self.listings.get(key, {})},
            )
        elif selector == "_rpc_forwardSocketSetup:" and self.targets:
            self._data(reader, argument, {"method": "Target.targetCreated", "params": {"targetInfo": PAGE_TARGET}})
        elif selector == "_rpc_forwardSocketData:":
            self._command(reader, argument, json.loads(argument["WIRSocketDataKey"]))

    def _data(self, reader: asyncio.StreamReader, argument: dict[str, Any], message: dict[str, Any]) -> None:
        self.tell(
            reader,
            "_rpc_applicationSentData:",
            {"WIRDestinationKey": argument["WIRSenderKey"], "WIRMessageDataKey": json.dumps(message).encode()},
        )

    def _command(self, reader: asyncio.StreamReader, argument: dict[str, Any], message: dict[str, Any]) -> None:
        wrapped = message.get("method") == "Target.sendMessageToTarget"
        inner = json.loads(message["params"]["message"]) if wrapped else message
        method, params = inner["method"], inner.get("params") or {}
        if method == "Console.enable":
            for said in self.console:
                self._reply(reader, argument, {"method": "Console.messageAdded", "params": {"message": said}}, wrapped)
        answer = self.script.answer(method, params, chrome=False)
        if wrapped:
            self._data(reader, argument, {"id": message["id"], "result": {}})
        if answer is not None:
            self._reply(reader, argument, {"id": inner["id"], **answer}, wrapped)

    def _reply(
        self, reader: asyncio.StreamReader, argument: dict[str, Any], message: dict[str, Any], wrapped: bool
    ) -> None:
        if wrapped:
            message = {
                "method": "Target.dispatchMessageFromTarget",
                "params": {"targetId": PAGE_TARGET["targetId"], "message": json.dumps(message)},
            }
        self._data(reader, argument, message)

    def sent_named(self, selector: str) -> list[dict[str, Any]]:
        return [argument for said, argument in self.sent if said == selector]


#: The target a made-up page says it is.
PAGE_TARGET = {"targetId": "page-1", "type": "page"}


def wir_app(name: str, *, active: bool = True, bundle: str = "", proxy: bool = False) -> dict[str, Any]:
    """An application as WebKit's inspector lists it."""
    app: dict[str, Any] = {"WIRApplicationNameKey": name, "WIRIsApplicationActiveKey": 2 if active else 0}
    if bundle:
        app["WIRApplicationBundleIdentifierKey"] = bundle
    if proxy:
        app["WIRIsApplicationProxyKey"] = True
    return app


def wir_page(page: int, *, title: str = "", url: str = "about:blank", kind: str = "WIRTypeWebPage") -> dict[str, Any]:
    """A page of an application's listing."""
    return {"WIRPageIdentifierKey": page, "WIRTitleKey": title, "WIRURLKey": url, "WIRTypeKey": kind}


class FakeDevTools:
    """The DevTools sockets of an Android device's WebViews: each answers HTTP ``/json/list`` with `pages[socket]`, and
    a page's WebSocket as `script` says. ``events`` are sent to a page once ``Runtime.enable`` is asked."""

    def __init__(
        self,
        pages: dict[str, list[dict[str, Any]]] | None = None,
        *,
        script: FakePageScript | None = None,
        events: list[dict[str, Any]] | None = None,
    ) -> None:
        self.pages = pages if pages is not None else {}
        self.script = script or FakePageScript()
        self.events = events or []
        #: Each socket opened.
        self.opened: list[str] = []
        #: What an HTTP request is answered with instead, by socket: raw bytes.
        self.http: dict[str, bytes] = {}
        #: What a WebSocket upgrade is answered with instead: raw bytes.
        self.upgrade: bytes | None = None
        #: Pings sent to each page before its answers, and the pongs heard.
        self.ping = False
        self.pongs = 0
        self.closes = 0
        self.readers: list[asyncio.StreamReader] = []

    async def opener(self, socket: str) -> tuple[asyncio.StreamReader, Any]:
        self.opened.append(socket)
        reader = asyncio.StreamReader()
        self.readers.append(reader)
        state: dict[str, Any] = {"buffer": bytearray(), "upgraded": False}

        def heard(data: bytes) -> None:
            buffer: bytearray = state["buffer"]
            buffer.extend(data)
            if not state["upgraded"]:
                if b"\r\n\r\n" not in buffer:
                    return
                head, _, rest = bytes(buffer).partition(b"\r\n\r\n")
                buffer[:] = rest
                self._request(reader, socket, head.decode(), state)
            while state["upgraded"]:
                frame = _client_frame(buffer)
                if frame is None:
                    return
                opcode, payload = frame
                if opcode == 0xA:
                    self.pongs += 1
                elif opcode == 0x8:
                    self.closes += 1
                else:
                    self._command(reader, json.loads(payload))

        return reader, FakeWriter(heard)

    def _request(self, reader: asyncio.StreamReader, socket: str, head: str, state: dict[str, Any]) -> None:
        if "Upgrade: websocket" in head:
            if self.upgrade is not None:
                reader.feed_data(self.upgrade)
                reader.feed_eof()
                return
            reader.feed_data(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n\r\n")
            state["upgraded"] = True
            if self.ping:
                reader.feed_data(struct.pack(">BB", 0x89, 2) + b"hi")
            return
        if socket in self.http:
            reader.feed_data(self.http[socket])
        else:
            body = json.dumps(self.pages.get(socket, [])).encode()
            reader.feed_data(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        reader.feed_eof()

    def _command(self, reader: asyncio.StreamReader, message: dict[str, Any]) -> None:
        method, params = message["method"], message.get("params") or {}
        if method == "Runtime.enable":
            for event in self.events:
                server_text(reader, json.dumps(event))
        answer = self.script.answer(method, params, chrome=True)
        if answer is not None:
            server_text(reader, json.dumps({"id": message["id"], **answer}))


def server_text(reader: asyncio.StreamReader, text: str, *, split: bool = False) -> None:
    """A server's unmasked text message -- in two frames, a text one and its continuation, when `split`."""
    payload = text.encode()
    if split and len(payload) > 1:
        reader.feed_data(_server_frame(0x01, payload[:1], final=False) + _server_frame(0x00, payload[1:], final=True))
    else:
        reader.feed_data(_server_frame(0x01, payload, final=True))


def _server_frame(opcode: int, payload: bytes, *, final: bool) -> bytes:
    first = (0x80 if final else 0) | opcode
    length = len(payload)
    if length < 126:
        return struct.pack(">BB", first, length) + payload
    if length < 1 << 16:
        return struct.pack(">BBH", first, 126, length) + payload
    return struct.pack(">BBQ", first, 127, length) + payload


def _client_frame(buffer: bytearray) -> tuple[int, bytes] | None:
    """The next frame a client sent, unmasked, taken from `buffer`; None while it is not all there."""
    if len(buffer) < 2:
        return None
    opcode, length, at = buffer[0] & 0x0F, buffer[1] & 0x7F, 2
    if length == 126:
        if len(buffer) < 4:
            return None
        (length,) = struct.unpack(">H", bytes(buffer[2:4]))
        at = 4
    elif length == 127:
        if len(buffer) < 10:
            return None
        (length,) = struct.unpack(">Q", bytes(buffer[2:10]))
        at = 10
    if len(buffer) < at + 4 + length:
        return None
    mask = bytes(buffer[at : at + 4])
    payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(buffer[at + 4 : at + 4 + length]))
    del buffer[: at + 4 + length]
    return opcode, payload


def square_shot(
    width: int,
    height: int,
    square: tuple[int, int, int] | None = None,
    *,
    turned: bool = False,
    noise: tuple[int, int, int, int] | None = None,
) -> Shot:
    """A screenshot `width` by `height` pixels: white, with a magenta square of side ``square[2]`` at ``square[:2]``,
    and a grey box over ``noise`` (left, top, width, height) -- a screen still moving. `turned` gives it the device's
    shape turned a quarter, as simctl's screenshot of a turned device is."""
    picture = Image.new("RGB", (height, width) if turned else (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(picture)
    if square is not None:
        left, top, side = square
        draw.rectangle((left, top, left + side - 1, top + side - 1), fill=(255, 0, 255))
    if noise is not None:
        left, top, wide, high = noise
        draw.rectangle((left, top, left + wide - 1, top + high - 1), fill=(60, 60, 60))
    out = BytesIO()
    picture.save(out, format="JPEG", quality=95)
    return Shot(out.getvalue(), picture.width, picture.height)


class ShotSource:
    """A screen whose screenshots are `shots` in turn, the last kept once they run out."""

    def __init__(self, shots: list[Shot]) -> None:
        self.shots = list(shots)
        self.asked: list[tuple[int, int]] = []

    async def screenshot(self, *, max_width: int, quality: int, crop: Crop | None = None) -> Shot:
        self.asked.append((max_width, quality))
        return self.shots.pop(0) if len(self.shots) > 1 else self.shots[0]


class CannedPage:
    """A page of `CannedWeb`: it answers ``eval`` with `CannedWeb.value`, logs `CannedWeb.messages`."""

    def __init__(self, info: PageInfo, web: CannedWeb) -> None:
        self.info = info
        self._web = web

    @property
    def alive(self) -> bool:
        return True

    async def evaluate(self, expression: str) -> Any:
        self._web.evaluated.append(expression)
        if isinstance(self._web.value, Exception):
            raise self._web.value
        return self._web.value

    async def highlight(self, x: float, y: float, width: float, height: float) -> None:
        return None

    async def hide(self) -> None:
        return None

    async def console(self) -> list[ConsoleMessage]:
        return list(self._web.messages)

    async def close(self) -> None:
        self._web.closed += 1


#: Each of SimMirror's page scripts, by the name `CannedWeb.answers` keys it with.
SCRIPT_NAMES = {
    scripts.DOM: "dom",
    scripts.STYLE: "style",
    scripts.TEXT: "text",
    scripts.BOX: "box",
    scripts.ELEMENTS: "elements",
    scripts.AUDIT: "audit",
    frames.BEGIN: "frames_begin",
    frames.END: "frames_end",
}


class CannedWeb(WebContent):
    """Web content whose pages are `listed` and whose scripts answer `answers` -- by script name, a value or an
    exception -- placed by `placed`, or refused by `layout_error`: for testing what reads a page, not the inspectors."""

    def __init__(
        self,
        listed: list[PageInfo] | Exception,
        answers: dict[str, Any] | None = None,
        *,
        placed: Layout | None = None,
        layout_error: Exception | None = None,
        open_error: Exception | None = None,
    ) -> None:
        super().__init__(simctl_for=_no_simctl, clock=lambda: 1000.0)
        self.listed = listed
        self.answers = answers or {}
        self.placed = placed if placed is not None else Layout(0.0, 62.0, 1.0)
        #: Where the page with an id is, when it is not at `placed`; its answers are keyed ``"elements PID:34/1"``.
        self.placed_by: dict[str, Layout] = {}
        self.layout_error = layout_error
        self.open_error = open_error
        #: What `CannedPage.evaluate` answers: a value, or an exception raised.
        self.value: Any = None
        self.messages: list[ConsoleMessage] = []
        self.ran: list[tuple[str, dict[str, Any] | None]] = []
        self.evaluated: list[str] = []
        self.closed = 0
        self.forgotten: list[str] = []
        self.turned: list[str] = []

    async def pages(self, device: Device) -> list[PageInfo]:
        if isinstance(self.listed, Exception):
            raise self.listed
        return list(self.listed)

    async def open(self, device: Device, wanted: str | None = None) -> WebPage:
        info = self.choose(await self.pages(device), wanted)
        if self.open_error is not None:
            raise self.open_error
        return CannedPage(info, self)

    async def run(self, page: WebPage, script: str, argument: dict[str, Any] | None = None) -> Any:
        name = SCRIPT_NAMES[script]
        self.ran.append((name, argument))
        answer = self.answers.get(f"{name} {page.info.id}", self.answers.get(name))
        if isinstance(answer, Exception):
            raise answer
        return answer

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
        if self.layout_error is not None:
            raise self.layout_error
        return self.placed_by.get(page.info.id, self.placed)

    def forget(self, udid: str) -> None:
        self.forgotten.append(udid)
        super().forget(udid)

    def moved(self, udid: str) -> None:
        self.turned.append(udid)
        super().moved(udid)


def _no_simctl(developer_dir: str) -> Any:
    raise AssertionError("canned web content asks no simctl")
