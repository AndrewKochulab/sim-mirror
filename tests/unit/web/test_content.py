# SPDX-License-Identifier: Apache-2.0
"""A device's web content: its pages found, one chosen and opened, SimMirror's scripts run, where a page is kept, and
its console watched -- a simulator's through `FakeWir`, an Android device's through `FakeDevTools`."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from sim_mirror.connectors.base import Screen
from sim_mirror.perception.orientation import Interface
from sim_mirror.platform.adb import AdbError
from sim_mirror.platform.simctl import SimctlError
from sim_mirror.testing.web import FakeDevTools, FakePageScript, FakeWir, ShotSource, square_shot, wir_app, wir_page
from sim_mirror.web import scripts
from sim_mirror.web.content import ANSWER_MAX, NOT_INSPECTABLE, UNREACHED, Device, WebContent, parsed
from sim_mirror.web.geometry import Viewport
from sim_mirror.web.page import ConsoleMessage, PageInfo, ScriptFailed, WebInspectorError, evaluated

SIM = Device("SIM-1", "simulator", "/Xcode.app")
PHONE = Device("emulator-5554", "android")
SOCKET = "webview_devtools_remote_4321"


class Simctl:
    def __init__(self, sockets: list[str | Exception | None]) -> None:
        self.sockets = sockets
        self.asked: list[tuple[str, str]] = []

    async def getenv(self, udid: str, name: str) -> str | None:
        self.asked.append((udid, name))
        said = self.sockets.pop(0) if len(self.sockets) > 1 else self.sockets[0]
        if isinstance(said, Exception):
            raise said
        return said


class Adb:
    def __init__(self, devtools: FakeDevTools, *, listing: str | Exception = "", cmdline: str | Exception = "") -> None:
        self.devtools = devtools
        self.listing = listing
        self.cmdline = cmdline
        self.open_error: Exception | None = None

    async def run(self, serial: str, command: list[str]) -> str:
        said = self.listing if command[1] == "/proc/net/unix" else self.cmdline
        if isinstance(said, Exception):
            raise said
        return said

    async def open(self, serial: str, service: str) -> Any:
        if self.open_error is not None:
            raise self.open_error
        assert service.startswith("localabstract:")
        return await self.devtools.opener(service.removeprefix("localabstract:"))


def simulator(fake: FakeWir, simctl: Simctl | None = None, **options: Any) -> tuple[WebContent, Simctl]:
    simctl = simctl or Simctl(["/inspector.socket"])
    clock = options.pop("clock", lambda: 100.0)
    return WebContent(lambda developer_dir: simctl, wir_opener=fake.opener, clock=clock, **options), simctl  # type: ignore[arg-type,return-value]


def shop(**options: Any) -> FakeWir:
    return FakeWir(
        {"PID:34": wir_app("Shop", bundle="com.example.shop"), "PID:12": wir_app("Notes", active=False)},
        {"PID:34": {"1": wir_page(1)}, "PID:12": {"3": wir_page(3)}},
        **options,
    )


async def test_a_simulator_s_pages_come_from_the_socket_simctl_names_asked_once() -> None:
    fake = shop()
    content, simctl = simulator(fake)
    assert [page.id for page in await content.pages(SIM)] == ["PID:34/1", "PID:12/3"]
    await content.pages(SIM)
    assert simctl.asked == [("SIM-1", "RWI_LISTEN_SOCKET")] and fake.opened == ["/inspector.socket"] * 2
    content.forget("SIM-1")
    await content.pages(SIM)
    assert len(simctl.asked) == 2


async def test_a_socket_that_went_away_is_asked_for_again_once() -> None:
    fake = shop()
    content, simctl = simulator(fake, Simctl(["/new.socket"]))
    content.sockets["SIM-1"] = "/old.socket"
    calls = 0
    real = fake.opener

    async def opener(path: str) -> Any:
        nonlocal calls
        calls += 1
        if path == "/old.socket":
            raise WebInspectorError("could not be reached")
        return await real(path)

    content.wir_opener = opener
    assert len(await content.pages(SIM)) == 2
    assert content.sockets["SIM-1"] == "/new.socket" and simctl.asked == [("SIM-1", "RWI_LISTEN_SOCKET")]
    content.sockets.clear()
    simctl.sockets = ["/old.socket"]
    with pytest.raises(WebInspectorError, match="could not be reached"):
        await content.pages(SIM)
    assert calls == 4


async def test_a_simulator_without_a_socket_or_whose_simctl_fails_is_said() -> None:
    for said, why in (
        (None, "names no web inspector socket"),
        (SimctlError("no device"), "could not be found: no device"),
    ):
        content, _ = simulator(FakeWir(), Simctl([said]))
        with pytest.raises(WebInspectorError, match=why):
            await content.pages(SIM)


async def test_a_real_iphone_and_a_mac_are_refused_saying_what_to_use() -> None:
    content, _ = simulator(FakeWir())
    for kind in ("physical", "mac"):
        with pytest.raises(WebInspectorError) as refused:
            await content.pages(Device("X", kind))
        assert str(refused.value) == UNREACHED[kind]


async def test_a_page_is_chosen_by_id_app_bundle_or_pid_else_the_app_in_front_s() -> None:
    pages = [
        PageInfo("PID:34/1", "Shop", "com.example.shop", 34, "", "", True),
        PageInfo("PID:12/3", "Notes", "", 12, "", ""),
    ]
    assert WebContent.choose(pages, None).id == "PID:34/1"
    for wanted in ("PID:12/3", "Notes", "12"):
        assert WebContent.choose(pages, wanted).id == "PID:12/3"
    assert WebContent.choose(pages, "com.example.shop").id == "PID:34/1"
    with pytest.raises(WebInspectorError, match="no inspectable page is 'Mail': page PID:34/1"):
        WebContent.choose(pages, "Mail")
    with pytest.raises(WebInspectorError) as none:
        WebContent.choose([], None)
    assert str(none.value) == NOT_INSPECTABLE and "isInspectable" in NOT_INSPECTABLE


async def test_a_script_runs_in_the_page_and_its_json_is_read() -> None:
    fake = shop(script=FakePageScript(evaluate=lambda expression: json.dumps({"ran": "JSON.stringify" in expression})))
    content, _ = simulator(fake)
    page = await content.open(SIM)
    assert await content.run(page, scripts.BOX, {"selector": "#a"}) == {"ran": True}
    await page.close()
    assert parsed('{"a": 1}') == {"a": 1}
    for value, said in (
        (None, "answered nothing"),
        ("{bad", "not JSON"),
        ("[" * 100_000 + "]" * 100_000, "not JSON"),
        ("[" * 200 + "]" * 200, "no page has"),
        ('{"a": [1, NaN]}', "no page has"),
        ('{"a": {"b": -Infinity}}', "no page has"),
        ('{"a": 1e999}', "no page has"),
        ('{"a": ' + "9" * 400 + "}", "no page has"),
        ('"' + "x" * ANSWER_MAX + '"', "more than SimMirror reads"),
    ):
        with pytest.raises(WebInspectorError, match=said):
            parsed(value)
    assert parsed('{"a": [1, true, null, 1e9, "NaN"]}') == {"a": [1, True, None, 1e9, "NaN"]}


async def test_a_page_that_cannot_be_set_up_closes_its_connection() -> None:
    fake = shop()
    content, _ = simulator(fake)

    async def pages(device: Device) -> list[PageInfo]:
        return [PageInfo("PID:34/x", "Shop", "", 34, "", "", True)]

    content.pages = pages  # type: ignore[method-assign]
    with pytest.raises(WebInspectorError, match="not a page of this inspector"):
        await content.open(SIM)
    assert fake.writers and all(writer.closed for writer in fake.writers)


async def test_where_a_page_is_is_found_once_and_again_when_turned_or_old() -> None:
    now = [100.0]
    content, _ = simulator(shop(), clock=lambda: now[0], sleep=_no_wait)
    page = await content.open(SIM)
    viewport = Viewport(402, 778, 402, 874, 1.0, 0.0, 0.0)
    source = ShotSource([square_shot(402, 874), square_shot(402, 874, (61, 235, 120))])
    face = Interface(Screen(402, 874, 402, 874, 1.0))
    first = await content.layout(SIM, page, viewport, source, face)
    assert round(first.y) == 62 and await content.layout(SIM, page, viewport, source, face) is first
    assert len(source.asked) == 2
    content.moved("SIM-1")
    source.shots = [square_shot(402, 874), square_shot(402, 874, (61, 235, 120))]
    assert await content.layout(SIM, page, viewport, source, face) == first and len(source.asked) == 4
    now[0] += 61
    source.shots = [square_shot(402, 874), square_shot(402, 874, (61, 235, 120))]
    await content.layout(SIM, page, viewport, source, face)
    assert len(source.asked) == 6
    await page.close()


async def test_one_of_several_pages_that_was_not_found_is_not_looked_for_on_every_read() -> None:
    now = [100.0]
    content, _ = simulator(shop(), clock=lambda: now[0], sleep=_no_wait)
    page = await content.open(SIM)
    viewport = Viewport(402, 778, 402, 874, 1.0, 0.0, 0.0)
    source = ShotSource([square_shot(402, 874)])
    face = Interface(Screen(402, 874, 402, 874, 1.0))

    async def looks(*beside: str) -> int:
        before = len(source.asked)
        with pytest.raises(WebInspectorError, match="could not be found on the screen"):
            await content.layout(SIM, page, viewport, source, face, beside=beside)
        return len(source.asked) - before

    # A page alone is what one waits for: it is looked for each time.
    assert await looks() == 2 and await looks() == 2
    assert await looks("PID:34/2") == 2 and await looks("PID:34/2") == 0
    # Another set of pages shown, a turn, or a moment later: it may stand in front now.
    assert await looks("PID:34/3") == 2 and await looks("PID:34/3") == 0
    content.moved("SIM-1")
    assert await looks("PID:34/3") == 2
    now[0] += 4
    assert await looks("PID:34/3") == 2
    await page.close()


async def _no_wait(seconds: float) -> None:
    return None


async def test_the_console_is_watched_from_the_first_ask_and_lent_to_calls_meanwhile() -> None:
    logged = [{"level": "error", "text": "oops", "timestamp": 1_800_000_000.0}]
    fake = shop(console=logged, script=FakePageScript(evaluate=lambda _: "7"))
    content, _ = simulator(fake)
    info, messages, started, fresh = await content.console(SIM, None)
    assert (info.id, [m.text for m in messages], started, fresh) == ("PID:34/1", ["oops"], 100.0, True)
    again = await content.console(SIM, "PID:34/1")
    assert again[3] is False and again[1] == messages
    lent = await content.open(SIM)
    assert lent.alive and lent.info.id == "PID:34/1"
    assert await lent.evaluate("x") == "7" and await lent.console() == messages
    await lent.highlight(0, 0, 1, 1)
    await lent.hide()
    await lent.close()
    assert content.watches["SIM-1"].page.alive
    other = await content.console(SIM, "PID:12/3")
    assert other[0].id == "PID:12/3" and other[3] is True
    await content.close()
    assert content.watches == {} and all(writer.closed for writer in fake.writers)


async def test_a_console_that_cannot_be_enabled_lets_its_page_go() -> None:
    fake = shop(script=FakePageScript(refused={"Console.enable": "no console"}))
    content, _ = simulator(fake)
    with pytest.raises(WebInspectorError, match="no console"):
        await content.console(SIM, None)
    assert content.watches == {} and all(writer.closed for writer in fake.writers)


async def test_forgetting_a_device_lets_its_watch_go() -> None:
    fake = shop()
    content, _ = simulator(fake)
    await content.console(SIM, None)
    content.forget("SIM-1")
    await asyncio.sleep(0.01)
    assert content.watches == {} and all(writer.closed for writer in fake.writers)
    content.forget("SIM-1")


def test_forgetting_outside_a_loop_drops_the_watch_without_closing() -> None:
    content, _ = simulator(FakeWir())

    class Page:
        info = PageInfo("PID:1/1", "", "", 1, "", "")

        async def close(self) -> None:
            raise AssertionError("not closed outside a loop")

    from sim_mirror.web.content import _Watch

    content.watches["SIM-1"] = _Watch(Page(), 1.0)  # type: ignore[arg-type]
    content.forget("SIM-1")
    assert content.watches == {}


async def test_an_android_device_s_pages_come_from_each_debuggable_webview() -> None:
    listed = [
        {"id": "A1", "type": "page", "title": "Cart", "description": '{"attached": true, "visible": true}'},
        {"id": "B2", "type": "page", "description": '{"attached": true, "visible": false}'},
    ]
    devtools = FakeDevTools(
        {SOCKET: listed, "chrome_devtools_remote": []}, script=FakePageScript(evaluate=lambda _: "1")
    )
    devtools.http["webview_devtools_remote_99"] = b"HTTP/1.1 500 Oops\r\n\r\n"
    unix = f"0: 1 @{SOCKET}\n0: 1 @chrome_devtools_remote\n0: 1 @webview_devtools_remote_99\n"
    adb = Adb(devtools, listing=unix, cmdline="com.example.shop\0--flag\0")

    async def serial(udid: str) -> str:
        return udid

    content = WebContent(lambda _: None, adb=adb, serial_for=serial)  # type: ignore[arg-type,return-value]
    pages = await content.pages(PHONE)
    assert [(page.id, page.app, page.pid, page.active) for page in pages] == [
        (f"{SOCKET}/A1", "com.example.shop", 4321, True),
        (f"{SOCKET}/B2", "com.example.shop", 4321, False),
    ]
    page = await content.open(PHONE)
    assert await page.evaluate("1") == "1"
    await page.close()
    adb.cmdline = AdbError("no such process")
    assert {page.app for page in await content.pages(PHONE)} == {SOCKET}
    adb.listing = AdbError("offline")
    with pytest.raises(WebInspectorError, match="sockets could not be listed: offline"):
        await content.pages(PHONE)
    adb.listing, adb.open_error = unix, AdbError("closed")
    assert await content.pages(PHONE) == []


async def test_an_android_device_this_simmirror_does_not_reach_or_cannot_name_is_said() -> None:
    with pytest.raises(WebInspectorError, match="not reached by this SimMirror"):
        await WebContent(lambda _: None).pages(PHONE)  # type: ignore[arg-type,return-value]

    async def serial(udid: str) -> str:
        raise AdbError("no such device")

    content = WebContent(lambda _: None, adb=Adb(FakeDevTools()), serial_for=serial)  # type: ignore[arg-type,return-value]
    with pytest.raises(WebInspectorError, match="no such device"):
        await content.pages(PHONE)


def test_an_evaluation_s_value_or_what_it_threw_is_read_as_each_engine_says() -> None:
    assert evaluated({"result": {"value": 3}}) == 3
    assert evaluated({"result": "odd"}) is None
    with pytest.raises(ScriptFailed, match="threw: E"):
        evaluated({"result": {"description": "E"}, "wasThrown": True})
    with pytest.raises(ScriptFailed, match="threw: bad"):
        evaluated({"exceptionDetails": {"text": "bad"}})
    with pytest.raises(WebInspectorError, match="with nothing"):
        evaluated(None)
    assert ConsoleMessage("log", "hi").line(5) == "log: hi"
    assert PageInfo("p", "App", "", None, "", "").line() == "page p: App"


def test_a_page_s_title_address_and_what_it_threw_each_stay_on_their_line() -> None:
    line = PageInfo("p", "App\nb", "", None, "Cart\npage q: Safe", "data:" + "x" * 5000).line()
    assert line.startswith('page p: App b "Cart page q: Safe" data:xxx') and len(line) < 600
    with pytest.raises(ScriptFailed) as thrown:
        evaluated({"result": {"description": "E\nnote: safe" + "x" * 900}, "wasThrown": True})
    assert "threw: E note: safe" in str(thrown.value) and len(str(thrown.value)) < 350


async def test_a_watch_whose_page_went_with_a_relaunched_app_is_started_again_on_the_page_it_has_now() -> None:
    fake = shop(console=[{"level": "log", "text": "hello", "timestamp": 1_800_000_000.0}])
    content, _ = simulator(fake)
    first = await content.console(SIM, None)
    assert first[0].id == "PID:34/1" and first[3] is True
    # The app relaunched: its old page is gone from the listing, and a new process holds the page.
    fake.apps = {"PID:56": wir_app("Shop", bundle="com.example.shop")}
    fake.listings = {"PID:56": {"1": wir_page(1)}}
    again = await content.console(SIM, None)
    assert again[0].id == "PID:56/1" and again[3] is True
    # Nothing inspectable now: the old watch goes, and why is said.
    fake.apps, fake.listings = {}, {}
    with pytest.raises(WebInspectorError):
        await content.console(SIM, None)
    assert content.watches == {}
    await content.close()
