# SPDX-License-Identifier: Apache-2.0
"""WebKit's remote inspector as a simulator serves it: apps and their pages listed, a page's target spoken to, its
answers, refusals, console and the end of its connection -- against `FakeWir`, over in-memory streams."""

from __future__ import annotations

import asyncio
import json
import plistlib
import re
import struct

import pytest

from sim_mirror.testing.web import FakePageScript, FakeWir, wir_app, wir_page
from sim_mirror.web import wir
from sim_mirror.web.page import PageInfo, ScriptFailed, WebInspectorError
from sim_mirror.web.wir import WirConnection, WirPage, encode, open_unix, read_message


def inspector(**options: object) -> FakeWir:
    apps = {
        "PID:12": wir_app("Notes", active=False),
        "PID:34": wir_app("Shop", bundle="com.example.shop"),
        "PID:56": wir_app("Proxy", proxy=True),
    }
    listings = {
        "PID:12": {"1": wir_page(1, title="Old")},
        "PID:34": {
            "1": wir_page(1, title="Cart", url="https://shop.test/"),
            "2": wir_page(2, kind="WIRTypeJavaScript"),
        },
    }
    return FakeWir(apps, listings, **options)  # type: ignore[arg-type]


async def test_pages_are_every_app_s_web_pages_with_the_app_in_front_first() -> None:
    fake = inspector()
    connection = await WirConnection.open("/sock", opener=fake.opener)
    pages = await connection.pages()
    await connection.close()
    assert [page.id for page in pages] == ["PID:34/1", "PID:12/1"]
    front = pages[0]
    assert (front.app, front.bundle_id, front.pid, front.title, front.url, front.active) == (
        "Shop", "com.example.shop", 34, "Cart", "https://shop.test/", True
    )  # fmt: skip
    assert front.line() == 'page PID:34/1: Shop pid 34 (in front) "Cart" https://shop.test/'
    assert pages[1].line() == 'page PID:12/1: Notes pid 12 "Old" about:blank'
    assert fake.opened == ["/sock"] and fake.sent[0][0] == "_rpc_reportIdentifier:"
    assert [a["WIRApplicationIdentifierKey"] for a in fake.sent_named("_rpc_forwardGetListing:")] == [
        "PID:12",
        "PID:34",
    ]
    assert all(argument["WIRConnectionIdentifierKey"] == connection.id for _, argument in fake.sent)
    assert fake.writers[0].closed


async def test_an_inspector_that_knows_no_app_lists_no_page_and_one_that_never_says_is_waited_for() -> None:
    connection = await WirConnection.open("/sock", opener=FakeWir().opener)
    assert await connection.pages() == []
    await connection.close()
    quiet = FakeWir()
    quiet.answers_apps = False
    connection = await WirConnection.open("/sock", opener=quiet.opener)
    assert await connection.pages(within=0.05) == []
    await connection.close()


async def test_apps_that_connect_update_and_leave_are_followed_and_odd_messages_ignored() -> None:
    fake = FakeWir()
    connection = await WirConnection.open("/sock", opener=fake.opener)
    reader = fake._readers[0]
    fake.tell(
        reader, "_rpc_applicationConnected:", {"WIRApplicationIdentifierKey": "PID:7", "WIRApplicationNameKey": "A"}
    )
    fake.tell(reader, "_rpc_applicationUpdated:", {"WIRApplicationIdentifierKey": 7})
    fake.tell(reader, "_rpc_applicationSentListing:", {"WIRApplicationIdentifierKey": "PID:7", "WIRListingKey": []})
    fake.tell(reader, "_rpc_applicationSentData:", {"WIRDestinationKey": "nobody", "WIRMessageDataKey": b"{}"})
    fake.tell(reader, "_rpc_applicationSentData:", {"WIRDestinationKey": "nobody", "WIRMessageDataKey": 5})
    fake.tell(reader, "_rpc_somethingElse:", {})
    fake.tell(reader, "_rpc_reportConnectedApplicationList:", {"WIRApplicationDictionaryKey": "none"})
    await asyncio.sleep(0.01)
    assert connection.apps == {} and connection.listings == {"PID:7": {}}
    fake.tell(reader, "_rpc_applicationConnected:", {"WIRApplicationIdentifierKey": "PID:7"})
    fake.tell(reader, "_rpc_applicationDisconnected:", {"WIRApplicationIdentifierKey": "PID:7"})
    await asyncio.sleep(0.01)
    assert connection.apps == {}
    await connection.close()


async def test_a_page_that_is_a_target_is_spoken_to_through_it_and_answers_its_value() -> None:
    script = FakePageScript(evaluate=lambda expression: f"ran {expression}")
    fake = inspector(script=script)
    connection = await WirConnection.open("/sock", opener=fake.opener)
    page = await WirPage(connection, (await connection.pages())[0]).start()
    assert page.alive
    assert await page.evaluate("1 + 1") == "ran 1 + 1"
    await page.highlight(10.4, 20.6, 40, 40)
    await page.hide()
    asked = [method for method, _ in script.asked]
    assert asked == ["Runtime.evaluate", "DOM.highlightRect", "DOM.hideHighlight"]
    assert script.asked[1][1] == {
        "x": 10, "y": 21, "width": 40, "height": 40, "color": wir.OUTLINE, "usePageCoordinates": False
    }  # fmt: skip
    wrapped = json.loads(fake.sent_named("_rpc_forwardSocketData:")[0]["WIRSocketDataKey"])
    assert wrapped["method"] == "Target.sendMessageToTarget" and wrapped["params"]["targetId"] == "page-1"
    setup = fake.sent_named("_rpc_forwardSocketSetup:")[0]
    assert (setup["WIRApplicationIdentifierKey"], setup["WIRPageIdentifierKey"]) == ("PID:34", 1)
    assert setup["WIRAutomaticallyPause"] is False
    await page.close()
    assert fake.sent[-1][0] == "_rpc_forwardDidClose:" and not page.alive


async def test_a_page_before_targets_is_spoken_to_directly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wir, "TARGET_WAIT_S", 0.01)
    fake = inspector(targets=False, script=FakePageScript(evaluate=lambda _: 3))
    connection = await WirConnection.open("/sock", opener=fake.opener)
    page = await WirPage(connection, (await connection.pages())[0]).start()
    assert await page.evaluate("x") == 3
    assert json.loads(fake.sent_named("_rpc_forwardSocketData:")[0]["WIRSocketDataKey"])["method"] == "Runtime.evaluate"
    await page.close()


async def test_a_refusal_a_throw_and_silence_are_each_said(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wir, "REQUEST_TIMEOUT_S", 0.05)
    script = FakePageScript(refused={"DOM.hideHighlight": "no highlight"}, silent={"DOM.highlightRect"}, throws="Boom")
    connection = await WirConnection.open("/sock", opener=inspector(script=script).opener)
    page = await WirPage(connection, (await connection.pages())[0]).start()
    with pytest.raises(WebInspectorError, match=re.escape("refused DOM.hideHighlight: no highlight")):
        await page.hide()
    with pytest.raises(WebInspectorError, match=re.escape("did not answer DOM.highlightRect within 0.05s")):
        await page.highlight(0, 0, 1, 1)
    with pytest.raises(ScriptFailed, match="threw: Boom"):
        await page.evaluate("throw")
    await page.close()


async def test_the_console_is_what_the_page_logs_once_it_is_enabled_and_is_disabled_on_close() -> None:
    logged = [
        {"level": "log", "text": "ready", "timestamp": 1_800_000_000.5, "source": "console-api"},
        {"text": "x" * 2000, "timestamp": 3},
    ]
    fake = inspector(console=logged)
    connection = await WirConnection.open("/sock", opener=fake.opener)
    page = await WirPage(connection, (await connection.pages())[0]).start()
    messages = await page.console()
    assert messages[0].line(1_800_000_002.0) == "1.5s ago log: ready" and messages[0].source == "console-api"
    assert messages[1].at is None and len(messages[1].text) == 1000 and messages[1].level == "log"
    assert await page.console() == messages
    assert [m for m, _ in fake.script.asked].count("Console.enable") == 1
    await page.close()
    assert "Console.disable" in [m for m, _ in fake.script.asked]


async def test_a_page_s_messages_that_are_not_json_or_not_for_anyone_are_let_pass() -> None:
    fake = inspector()
    connection = await WirConnection.open("/sock", opener=fake.opener)
    page = await WirPage(connection, (await connection.pages())[0]).start()
    sender = fake.sent_named("_rpc_forwardSocketSetup:")[0]["WIRSenderKey"]
    reader = fake._readers[0]
    for data in (b"not json", b"[1]"):
        fake.tell(reader, "_rpc_applicationSentData:", {"WIRDestinationKey": sender, "WIRMessageDataKey": data})
    inner = {"method": "Target.dispatchMessageFromTarget", "params": {"message": "{bad"}}
    fake.tell(
        reader, "_rpc_applicationSentData:", {"WIRDestinationKey": sender, "WIRMessageDataKey": json.dumps(inner)}
    )
    fake.tell(
        reader,
        "_rpc_applicationSentData:",
        {"WIRDestinationKey": sender, "WIRMessageDataKey": json.dumps({"method": "Target.targetCreated"})},
    )
    fake.tell(reader, "_rpc_applicationSentData:", {"WIRDestinationKey": sender, "WIRMessageDataKey": b'{"id": 99}'})
    assert await page.evaluate("1") is None
    await page.close()


async def test_a_connection_or_page_never_started_closes_all_the_same() -> None:
    fake = inspector()
    reader, writer = await fake.opener("/sock")
    connection = WirConnection(reader, writer)
    page = WirPage(connection, PageInfo("PID:34/1", "Shop", "", 34, "", ""))
    await page.close()
    assert writer.closed and fake.sent_named("_rpc_forwardDidClose:")


async def test_a_page_id_that_is_not_the_inspector_s_is_refused() -> None:
    connection = await WirConnection.open("/sock", opener=FakeWir().opener)
    with pytest.raises(WebInspectorError, match="not a page of this inspector: chrome/x"):
        WirPage(connection, PageInfo("chrome/x", "a", "", None, "", ""))
    await connection.close()


async def test_an_inspector_that_closes_is_said_and_a_failed_send_too() -> None:
    fake = inspector()
    connection = await WirConnection.open("/sock", opener=fake.opener)
    fake.end()
    await asyncio.sleep(0.01)
    assert not connection.alive
    with pytest.raises(WebInspectorError, match="closed the connection"):
        await connection.pages()
    await connection.close()
    fake = inspector()
    connection = await WirConnection.open("/sock", opener=fake.opener)
    fake.writers[0].drain_error = OSError("broken pipe")
    with pytest.raises(WebInspectorError, match="stopped listening: broken pipe"):
        await connection.pages()
    await connection.close()


async def test_a_page_whose_inspector_went_away_closes_without_a_word() -> None:
    fake = inspector()
    connection = await WirConnection.open("/sock", opener=fake.opener)
    page = await WirPage(connection, (await connection.pages())[0]).start()
    await page.console()
    fake.end()
    await asyncio.sleep(0.01)
    await page.close()
    assert fake.sent[-1][0] != "_rpc_forwardDidClose:"


async def test_messages_are_framed_property_lists_and_bad_ones_are_refused() -> None:
    frame = encode("_rpc_x:", {"a": 1})
    assert struct.unpack(">I", frame[:4])[0] == len(frame) - 4
    reader = asyncio.StreamReader()
    reader.feed_data(frame)
    assert await read_message(reader) == ("_rpc_x:", {"a": 1})
    for body, said in (
        (b"nonsense", "not a property list"),
        (plistlib.dumps([1], fmt=plistlib.FMT_BINARY), "not a dictionary"),
    ):
        reader = asyncio.StreamReader()
        reader.feed_data(struct.pack(">I", len(body)) + body)
        with pytest.raises(WebInspectorError, match=said):
            await read_message(reader)
    reader = asyncio.StreamReader()
    reader.feed_data(struct.pack(">I", wir.MESSAGE_MAX + 1))
    with pytest.raises(WebInspectorError, match="a message of"):
        await read_message(reader)
    reader = asyncio.StreamReader()
    body = plistlib.dumps({"__selector": "s", "__argument": [1]}, fmt=plistlib.FMT_BINARY)
    reader.feed_data(struct.pack(">I", len(body)) + body)
    assert await read_message(reader) == ("s", {})


async def test_a_socket_that_is_not_there_is_said(tmp_path: object) -> None:
    with pytest.raises(WebInspectorError, match="could not be reached"):
        await open_unix("/nonexistent/simmirror-test.socket")
