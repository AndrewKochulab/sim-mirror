# SPDX-License-Identifier: Apache-2.0
"""Chrome DevTools as an Android WebView serves it: its sockets found, its pages listed over HTTP, and a page spoken to
over a WebSocket -- against `FakeDevTools`, over in-memory streams."""

from __future__ import annotations

import asyncio
import json
import re
import struct

import pytest

from sim_mirror.testing.web import FakeDevTools, FakePageScript, FakeWriter, server_text
from sim_mirror.web import cdp
from sim_mirror.web.cdp import CdpPage, WebSocket, devtools_sockets, get_json, page_infos
from sim_mirror.web.page import PageInfo, ScriptFailed, WebInspectorError

SOCKET = "webview_devtools_remote_4321"
LISTING = [
    {
        "id": "A1",
        "type": "page",
        "title": "Cart",
        "url": "https://shop.test/",
        "description": '{"attached": true, "visible": true}',
    },
    {"id": "B2", "type": "page", "title": "Hidden", "url": "", "description": '{"attached": true, "visible": false}'},
    {"id": "C3", "type": "service_worker"},
    {"type": "page"},
    {"id": "D4", "description": "not json"},
    "nonsense",
]


def info(page: str = "A1") -> PageInfo:
    return PageInfo(f"{SOCKET}/{page}", "com.example.shop", "com.example.shop", 4321, "", "")


def test_the_devtools_sockets_are_a_webview_s_with_its_pid_and_chrome_s_once_each() -> None:
    listed = (
        "Num RefCount Protocol Flags Type St Inode Path\n"
        "0000: 00000002 00000000 00010000 0001 01 123 @webview_devtools_remote_4321\n"
        "0000: 00000002 00000000 00010000 0001 01 124 @webview_devtools_remote_4321\n"
        "0000: 00000002 00000000 00010000 0001 01 125 @chrome_devtools_remote\n"
        "0000: 00000002 00000000 00010000 0001 01 126 /dev/socket/zygote\n"
    )
    assert devtools_sockets(listed) == [("webview_devtools_remote_4321", 4321), ("chrome_devtools_remote", None)]


def test_a_listing_s_pages_are_its_own_and_visible_ones_are_in_front() -> None:
    pages = page_infos(LISTING, SOCKET, 4321, "com.example.shop")
    assert [(page.id, page.active, page.title) for page in pages] == [
        (f"{SOCKET}/A1", True, "Cart"),
        (f"{SOCKET}/B2", False, "Hidden"),
        (f"{SOCKET}/D4", False, ""),
    ]
    assert page_infos({"not": "a list"}, SOCKET, None, "x") == []


async def test_the_page_list_is_json_over_http_and_bad_answers_are_said() -> None:
    fake = FakeDevTools({SOCKET: LISTING})
    assert await get_json(fake.opener, SOCKET, "/json/list") == LISTING
    fake.http[SOCKET] = b"HTTP/1.1 200 OK\r\n\r\n[1, 2]"
    assert await get_json(fake.opener, SOCKET, "/json/list") == [1, 2]
    for answer, said in (
        (b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n", "answered /json/list with 404"),
        (b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nnot", "did not answer with JSON"),
        (b"garbage", "did not answer with HTTP"),
        (b"HTTP/1.1 200 OK\r\nContent-Length: 30\r\n\r\n[]", "stopped answering"),
        (b"HTTP/x\r\n\r\n", "answered /json/list with 0"),
    ):
        fake.http[SOCKET] = answer
        with pytest.raises(WebInspectorError, match=said):
            await get_json(fake.opener, SOCKET, "/json/list")


async def test_a_page_is_spoken_to_over_its_websocket_and_answers() -> None:
    script = FakePageScript(evaluate=lambda expression: "x" * 70_000 if expression == "big" else 7)
    fake = FakeDevTools(script=script)
    fake.ping = True
    page = await CdpPage.open(fake.opener, info())
    assert page.alive
    assert await page.evaluate("1") == 7
    assert await page.evaluate("big") == "x" * 70_000
    await page.evaluate("y" * 300)
    await page.evaluate("w" * 70_000)
    await page.highlight(1.4, 2.6, 40, 40)
    await page.highlight(0, 0, 1, 1)
    await page.hide()
    methods = [method for method, _ in script.asked]
    assert methods == [
        "Runtime.evaluate", "Runtime.evaluate", "Runtime.evaluate", "Runtime.evaluate", "DOM.enable", "Overlay.enable",
        "Overlay.highlightRect", "Overlay.highlightRect", "Overlay.hideHighlight",
    ]  # fmt: skip
    assert script.asked[0][1]["silent"] is True
    assert script.asked[6][1] == {"x": 1, "y": 3, "width": 40, "height": 40, "color": cdp.OUTLINE}
    assert fake.pongs == 1 and fake.opened == [SOCKET]
    await page.close()
    assert fake.closes == 1


async def test_the_console_is_what_chrome_replays_once_the_runtime_is_enabled() -> None:
    events = [
        {
            "method": "Runtime.consoleAPICalled",
            "params": {
                "type": "warning",
                "args": [{"value": "low"}, {"description": "Object"}, 3],
                "timestamp": 1_800_000_000_500,
            },
        },
        {
            "method": "Runtime.exceptionThrown",
            "params": {
                "exceptionDetails": {"exception": {"description": "TypeError: x"}},
                "timestamp": 1_800_000_001_000,
            },
        },
        {"method": "Runtime.exceptionThrown", "params": {"exceptionDetails": {"text": "Uncaught"}}},
        {"method": "Runtime.consoleAPICalled", "params": {}},
    ]
    fake = FakeDevTools(events=events)
    page = await CdpPage.open(fake.opener, info())
    messages = await page.console()
    assert [(m.level, m.text, m.at) for m in messages] == [
        ("warning", "low Object", 1_800_000_000.5),
        ("error", "TypeError: x", 1_800_000_001.0),
        ("error", "Uncaught", None),
        ("log", "", None),
    ]
    assert await page.console() == messages and [m for m, _ in fake.script.asked].count("Runtime.enable") == 1
    await page.close()


async def test_a_refusal_a_throw_and_silence_are_each_said(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cdp, "REQUEST_TIMEOUT_S", 0.05)
    script = FakePageScript(refused={"Overlay.hideHighlight": "no overlay"}, silent={"DOM.enable"}, throws="Boom")
    page = await CdpPage.open(FakeDevTools(script=script).opener, info())
    with pytest.raises(WebInspectorError, match=re.escape("refused Overlay.hideHighlight: no overlay")):
        await page.hide()
    with pytest.raises(WebInspectorError, match=re.escape("did not answer DOM.enable within 0.05s")):
        await page.highlight(0, 0, 1, 1)
    with pytest.raises(ScriptFailed, match="threw: Boom"):
        await page.evaluate("x")
    await page.close()


async def test_a_page_whose_connection_ends_fails_what_waits_and_what_comes_after() -> None:
    script = FakePageScript(silent={"Runtime.evaluate"})
    fake = FakeDevTools(script=script)
    page = await CdpPage.open(fake.opener, info())
    waiting = asyncio.ensure_future(page.evaluate("1"))
    await asyncio.sleep(0.01)
    fake.readers[0].feed_data(struct.pack(">BB", 0x88, 0))
    with pytest.raises(WebInspectorError, match="connection ended: the page closed its DevTools connection"):
        await waiting
    assert not page.alive
    with pytest.raises(WebInspectorError, match="connection ended"):
        await page.hide()
    await page.close()


async def test_messages_in_frames_of_every_size_are_read_and_odd_ones_let_pass() -> None:
    fake = FakeDevTools(script=FakePageScript(silent={"Runtime.evaluate"}))
    page = await CdpPage.open(fake.opener, info())
    waiting = asyncio.ensure_future(page.evaluate("1"))
    await asyncio.sleep(0.01)
    reader = fake.readers[0]
    server_text(reader, "not json")
    server_text(reader, "[1]")
    reader.feed_data(struct.pack(">BB", 0x8A, 0))
    server_text(reader, json.dumps({"id": 1, "result": {"result": {"value": "z" * 70_000}}}), split=True)
    assert await waiting == "z" * 70_000
    await page.close()


async def test_a_page_that_cannot_be_opened_says_why() -> None:
    fake = FakeDevTools()
    fake.upgrade = b"HTTP/1.1 404 Not Found\r\n\r\n"
    with pytest.raises(WebInspectorError, match=r"refused the page's WebSocket \(404\)"):
        await CdpPage.open(fake.opener, info())
    fake.upgrade = b"HTTP/1.1 101"
    with pytest.raises(WebInspectorError, match=re.escape("did not answer with HTTP")):
        await CdpPage.open(fake.opener, info())

    async def broken(socket: str) -> tuple[asyncio.StreamReader, FakeWriter]:
        writer = FakeWriter(lambda _: None)
        writer.drain_error = OSError("reset")
        return asyncio.StreamReader(), writer

    with pytest.raises(WebInspectorError, match="could not be opened: reset"):
        await CdpPage.open(broken, info())  # type: ignore[arg-type]
    with pytest.raises(WebInspectorError, match="not a page of a DevTools socket"):
        await CdpPage.open(fake.opener, PageInfo("A1", "", "", None, "", ""))


async def test_a_send_that_fails_and_a_message_too_big_are_said(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDevTools()
    page = await CdpPage.open(fake.opener, info())
    writer = page._socket._writer
    assert isinstance(writer, FakeWriter)
    writer.drain_error = OSError("broken pipe")
    with pytest.raises(WebInspectorError, match="connection ended: broken pipe"):
        await page.hide()
    await page.close()
    monkeypatch.setattr(cdp, "MESSAGE_MAX", 10)
    reader = asyncio.StreamReader()
    reader.feed_data(struct.pack(">BBQ", 0x81, 127, 11))
    with pytest.raises(WebInspectorError, match="a message of 11 bytes"):
        await WebSocket(reader, FakeWriter(lambda _: None)).receive()  # type: ignore[arg-type]
    masked = asyncio.StreamReader()
    masked.feed_data(struct.pack(">BB", 0x81, 0x82) + b"\x01\x01\x01\x01" + bytes([ord("h") ^ 1, ord("i") ^ 1]))
    assert await WebSocket(masked, FakeWriter(lambda _: None)).receive() == "hi"  # type: ignore[arg-type]


async def test_a_page_never_pumped_closes_all_the_same() -> None:
    fake = FakeDevTools()
    reader, writer = await fake.opener(SOCKET)
    page = CdpPage(WebSocket(reader, writer), info())
    await page.close()
    assert writer.closed
