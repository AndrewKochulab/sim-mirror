# SPDX-License-Identifier: Apache-2.0
"""A person's routes for what an agent can do on a device: each done by the agents' own tool, refused where the device
cannot do it, where a build has it, and never held back by an agent at work on it."""

from __future__ import annotations

import asyncio
import io
import json
import plistlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import APIRouter
from jsonschema import Draft202012Validator
from PIL import Image
from referencing import Registry, Resource
from tests.unit.server.test_routes import PRO_MAX_UDID, SMALL_UDID, Served, served

from sim_mirror.connectors.base import SERVED, Capability, Shot, with_calls
from sim_mirror.connectors.idb import connector as idb
from sim_mirror.connectors.native import connector as native
from sim_mirror.core.instance import DeviceInstance
from sim_mirror.core.runtime import PERSON
from sim_mirror.platform.crash_reports import CRASH_REPORTS_DIR_ENV
from sim_mirror.platform.device_data import DEVICES_DIR_ENV
from sim_mirror.seams import Caller
from sim_mirror.server.http_routes import create_http_router
from sim_mirror.server.place_routes import REFUSED_HEADER, add_place_routes
from sim_mirror.testing.fakes import BOOTED_UDID, FULL_CONTROL
from sim_mirror.testing.rig import VIEW_ONLY, scope
from sim_mirror.tools.context import NOT_RUNNING

ROUTE = "/api/v1/scopes/tp-1"
APP = "com.example.probe.notes"
AGENT = Caller(scope(), key="agent-1", title="Codex")
#: Every route with a call that is good, and the capability it cannot do without.
CALLS: list[tuple[str, str, Any, Capability]] = [
    ("POST", "/device/rotate", {"to": "landscape_left"}, Capability.ROTATE),
    ("POST", "/pictures", {"label": "Home"}, Capability.SCREENSHOT),
    ("GET", "/apps", None, Capability.APP_LAUNCH),
    ("POST", "/apps", {"path": "APP"}, Capability.APP_INSTALL),
    ("GET", f"/apps/{APP}", None, Capability.APP_LAUNCH),
    ("POST", f"/apps/{APP}/launch", {"fresh": True}, Capability.APP_LAUNCH),
    ("POST", f"/apps/{APP}/close", None, Capability.APP_LAUNCH),
    ("POST", "/link", {"url": "notes://lists/weekend"}, Capability.OPEN_URL),
    ("GET", "/logs", None, Capability.LOGS),
    ("GET", "/crashes", None, Capability.LOGS),
    ("GET", "/state", None, Capability.LIFECYCLE),
    ("PUT", "/state", None, Capability.LIFECYCLE),
    ("DELETE", "/state", None, Capability.LIFECYCLE),
    ("GET", "/elements", None, Capability.ELEMENT_TREE),
    ("POST", "/checks/audit", {}, Capability.ELEMENT_TREE),
    ("POST", "/checks/compare", {"save_baseline": True, "reference": "home.png"}, Capability.SCREENSHOT),
    ("POST", "/checks/looks", {"appearance": ["light", "dark"]}, Capability.SCREENSHOT),
    ("POST", "/checks/motion", {"max_ms": 500, "settle_ms": 100}, Capability.SCREENSHOT),
]
#: Those that change the device, so a build or a test run keeps them off.
CHANGING = ("/device/rotate", "/apps", f"/apps/{APP}/launch", f"/apps/{APP}/close", "/link")
CHANGING_CHECKS = ("/checks/looks", "/checks/motion")
#: What each answers, as `protocol/v1/http.schema.json` defines it; every other is a plain `PlaceAnswer`.
ANSWERS = {
    "/apps": "AppsAnswer",
    "/logs": "LogAnswer",
    "/crashes": "CrashesAnswer",
    "/state": "StateAnswer",
    "/elements": "ElementsAnswer",
    "/pictures": "PictureAnswer",
}
PROTOCOL = Path(__file__).resolve().parents[3] / "protocol" / "v1"
SCHEMAS = {path.name: json.loads(path.read_text()) for path in PROTOCOL.glob("*.schema.json")}
REGISTRY: Registry[Any] = Registry().with_resources(
    (schema["$id"], Resource.from_contents(schema)) for schema in SCHEMAS.values()
)
IDS = [f"{method} {path}" for method, path, _, _ in CALLS]


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Served:
    """A host with its device's apps, folders and reports under the test's own root."""
    monkeypatch.setenv(DEVICES_DIR_ENV, str(tmp_path / "devices"))
    monkeypatch.setenv(CRASH_REPORTS_DIR_ENV, str(tmp_path / "crashes"))
    site = served(tmp_path)

    async def ticking(seconds: float) -> None:
        """Time goes on while a check plays, or it would never be over."""
        site.rig.clock.advance(seconds)
        await asyncio.sleep(0)

    site.runtime.sleep = site.runtime.actions._sleep = ticking
    built = tmp_path / "out" / "Notes.app"
    built.mkdir(parents=True)
    info = {"CFBundleIdentifier": APP, "CFBundleName": "Notes", "CFBundleShortVersionString": "1.4"}
    (built / "Info.plist").write_bytes(plistlib.dumps(info | {"CFBundleVersion": "318"}))
    for udid in (BOOTED_UDID, PRO_MAX_UDID):
        there = tmp_path / "devices" / udid / "data" / "Containers" / "Bundle" / "Application" / "A1" / "Notes.app"
        there.mkdir(parents=True)
        (there / "Info.plist").write_bytes((built / "Info.plist").read_bytes())
    site.rig.policy.roots = (tmp_path / "out",)
    site.rig.config.set(recording_folder=str(tmp_path / "Movies"))
    site.rig.memory.choose(scope(), False, BOOTED_UDID)
    site.rig.idb.capabilities = FULL_CONTROL | {Capability.ROTATE}
    site.rig.xcrun.on("simctl", "get_app_container", out=f"{built}\n")
    site.rig.xcrun.on("simctl", "launch", out=f"{APP}: 4242\n")
    site.rig.xcrun.on("simctl", "spawn", BOOTED_UDID, "launchctl", "list", out=running())
    for udid in (BOOTED_UDID, PRO_MAX_UDID):
        for option, value in (("appearance", "light"), ("content_size", "large"), ("increase_contrast", "disabled")):
            site.rig.xcrun.on("simctl", "ui", udid, option, out=f"{value}\n")
    site.rig.idb.engine.shot = Shot(picture_of("white"), 402, 874)
    lines = "".join(f"line {n}\n" for n in range(9))
    site.rig.xcrun.on("simctl", "spawn", BOOTED_UDID, "log", out=f"Timestamp\n{lines}")
    return site


def picture_of(colour: str, form: str = "JPEG") -> bytes:
    held = io.BytesIO()
    Image.new("RGB", (402, 874), colour).save(held, format=form)
    return held.getvalue()


def crashed(site: Served, name: str, app: str, **ran_on: str) -> None:
    """A crash report in the Mac's folder, naming where the app ran as `ran_on` has it."""
    folder = site.rig.root / "crashes"
    folder.mkdir(exist_ok=True)
    body = json.dumps({**ran_on, "exception": {"type": "EXC_CRASH", "signal": "SIGABRT"}})
    (folder / f"{name}.ips").write_text(json.dumps({"bundleID": app, "platform": 7}) + "\n" + body.replace("/", "\\/"))


def group_of(udid: str) -> str:
    return f"com.apple.CoreSimulator.SimDevice.{udid}"


def running() -> str:
    return f"PID\tStatus\tLabel\n4242\t0\tUIKitApplication:{APP}[1a2b][rb-legacy]\n"


async def up(site: Served) -> DeviceInstance:
    await site.started()
    instance = site.runtime.manager.instance(scope())
    assert instance is not None
    return instance


async def ask(
    site: Served, method: str, path: str, body: Any = None, *, status: int = 200, **query: Any
) -> httpx.Response:
    if isinstance(body, dict) and body.get("path") == "APP":
        body = {"path": str(site.rig.root / "out" / "Notes.app")}
    if isinstance(body, dict) and body.get("reference") is not None:
        body = body | {"reference": str(site.rig.root / "Movies" / body["reference"])}
    async with site.http() as http:
        answer = await http.request(method, ROUTE + path, json=body, params=query)
    assert answer.status_code == status, answer.text
    return answer


async def found(site: Served, method: str, path: str, body: Any = None, **query: Any) -> dict[str, Any]:
    data: dict[str, Any] = (await ask(site, method, path, body, **query)).json()["data"]
    kind = "AppAnswer" if method == "GET" and path == f"/apps/{APP}" else ANSWERS.get(path, "PlaceAnswer")
    kind = "PlaceAnswer" if method == "POST" and path == "/apps" else kind
    schema = {"$ref": f"{SCHEMAS['http.schema.json']['$id']}#/$defs/{kind}"}
    Draft202012Validator(schema, registry=REGISTRY).validate(data)
    return data


# -- every route -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("method", "path", "body", "needs"), CALLS, ids=IDS)
async def test_each_is_done_on_the_device_and_answered_in_fields(
    site: Served, method: str, path: str, body: Any, needs: Capability
) -> None:
    await up(site)
    if method == "DELETE":
        await found(site, "PUT", "/state")
    data = await found(site, method, path, body)
    assert data["passed"] is True, data["said"]


@pytest.mark.parametrize(("method", "path", "body", "needs"), CALLS, ids=IDS)
async def test_each_is_refused_when_the_device_cannot_do_it(
    site: Served, method: str, path: str, body: Any, needs: Capability
) -> None:
    instance = await up(site)
    site.rig.config.set(ocr_mode="off")
    instance.capabilities = instance.capabilities - {needs}
    answer = await ask(site, method, path, body, status=409)
    assert answer.headers[REFUSED_HEADER] == "unsupported"
    assert needs.value in answer.json()["detail"] or "cannot turn it" in answer.json()["detail"]


@pytest.mark.parametrize(("method", "path", "body", "needs"), CALLS, ids=IDS)
async def test_each_is_refused_while_no_device_runs_and_starts_none(
    site: Served, method: str, path: str, body: Any, needs: Capability
) -> None:
    answer = await ask(site, method, path, body, status=409)
    assert answer.json()["detail"] == "the device is not running; start it first"
    assert answer.headers[REFUSED_HEADER] == "unavailable"
    assert site.runtime.manager.instance(scope()) is None


@pytest.mark.parametrize(("method", "path", "body", "needs"), CALLS, ids=IDS)
async def test_a_build_keeps_the_device_to_itself_and_looking_goes_on(
    site: Served, method: str, path: str, body: Any, needs: Capability
) -> None:
    instance = await up(site)
    if method == "DELETE":
        await found(site, "PUT", "/state")
    instance.busy = "running tests"
    if (method == "POST" and path in (*CHANGING, *CHANGING_CHECKS)) or method == "DELETE":
        answer = await ask(site, method, path, body, status=409)
        assert answer.headers[REFUSED_HEADER] == "busy" and "running tests" in answer.json()["detail"]
    else:
        assert (await found(site, method, path, body))["passed"] is True


@pytest.mark.parametrize(("method", "path", "body", "needs"), CALLS, ids=IDS)
async def test_a_person_does_not_wait_for_an_agent_that_drives_the_device(
    site: Served, method: str, path: str, body: Any, needs: Capability
) -> None:
    instance = await up(site)
    if method == "DELETE":
        await found(site, "PUT", "/state")
    site.rig.config.set(device_exclusive="all", agent_observe=True)
    site.runtime.drivers.take(AGENT, instance, exclusive=True, steal=False)
    if path in CHANGING_CHECKS:
        # A check that plays for a while would spoil the step the agent is in the middle of.
        answer = await ask(site, method, path, body, status=409)
        assert answer.headers[REFUSED_HEADER] == "held" and "Codex is working on" in answer.json()["detail"]
        site.runtime.drivers.done(AGENT, instance)
    events = instance.events.subscribe()
    assert (await found(site, method, path, body))["passed"] is True
    kinds = [events.get_nowait()["type"] for _ in range(events.qsize())]
    assert not [kind for kind in kinds if kind.startswith("agent")], "no agent's pointer is drawn for a person"
    assert instance.driver is None or instance.driver.title == "Codex"


@pytest.mark.parametrize(("method", "path", "body", "needs"), CALLS, ids=IDS)
async def test_each_acts_on_the_device_the_address_names(
    site: Served, method: str, path: str, body: Any, needs: Capability
) -> None:
    own = await up(site)
    other = await site.runtime.manager.ensure(scope(), PRO_MAX_UDID)
    assert other.task is not None
    await other.task
    before = len(site.rig.argv())
    if method == "DELETE":
        await found(site, "PUT", "/state", udid=PRO_MAX_UDID)
    data = await found(site, method, path, body, udid=PRO_MAX_UDID)
    assert data["device"] is None or data["device"]["udid"] == PRO_MAX_UDID
    asked = [args for args in site.rig.argv()[before:] if args[:2] != ("simctl", "list")]
    assert not [args for args in asked if own.udid in args], "the scope's own device is left alone"
    assert site.runtime.manager.default_udid(scope()) == own.udid
    unknown = await ask(site, method, path, body, status=404, udid="00000000-0000-0000-0000-000000000001")
    assert "no" in unknown.json()["detail"].lower()


async def test_a_view_only_device_is_looked_at_and_never_turned(tmp_path: Path, site: Served) -> None:
    site.rig.idb.capabilities = VIEW_ONLY
    await up(site)
    assert (await found(site, "GET", "/apps"))["apps"]
    assert (await found(site, "POST", "/pictures"))["pictures"]
    for path in ("/device/rotate", "/checks/motion"):
        body = {"to": "portrait"} if path == "/device/rotate" else {"steps": [{"tap": [10, 10]}]}
        assert (await ask(site, "POST", path, body, status=409)).headers[REFUSED_HEADER] == "unsupported"


# -- one by one ------------------------------------------------------------------------------------------------------


async def test_the_apps_say_their_version_and_which_runs_and_an_app_what_it_may_use(site: Served) -> None:
    await up(site)
    listed = (await found(site, "GET", "/apps"))["apps"]
    expected = {"bundle_id": APP, "name": "Notes", "version": "1.4 (318)", "running": True, "in_front": None}
    assert listed == [expected]
    one = await found(site, "GET", f"/apps/{APP}")
    assert (one["installed"], one["version"], one["permissions"]) == (True, "1.4 (318)", {})


async def test_an_app_is_opened_as_it_was_or_from_new_and_closed(site: Served) -> None:
    await up(site)
    assert (await found(site, "POST", f"/apps/{APP}/launch"))["pid"] == 4242
    again = await found(site, "POST", f"/apps/{APP}/launch", {"args": ["-seed", "1"]})
    assert again["already_running"] is True
    assert (await found(site, "POST", f"/apps/{APP}/launch", {"fresh": True}))["already_running"] is False
    launched = [args for args in site.rig.argv() if args[:2] == ("simctl", "launch")]
    assert "--terminate-running-process" in launched[-1] and "--terminate-running-process" not in launched[0]
    assert (await found(site, "POST", f"/apps/{APP}/close"))["was_running"] is True


async def test_what_may_be_installed_is_the_hosts_to_say_and_a_link_is_held_to_its_scheme(site: Served) -> None:
    await up(site)
    site.rig.policy.roots = (site.rig.root / "elsewhere",)
    refused = await ask(site, "POST", "/apps", {"path": "APP"}, status=403)
    assert refused.headers[REFUSED_HEADER] == "not_allowed" and "only an app built inside" in refused.json()["detail"]
    assert (await ask(site, "POST", "/link", {"url": "weekend"}, status=400)).headers[REFUSED_HEADER] == "bad_arguments"
    assert (await ask(site, "POST", "/link", {"url": "file:///etc/hosts"}, status=403)).json()["detail"]
    assert not [args for args in site.rig.argv() if args[:2] in (("simctl", "install"), ("simctl", "openurl"))]


async def test_the_log_comes_in_pages_from_the_newest(site: Served) -> None:
    await up(site)
    page = await found(site, "GET", "/logs", lines=4)
    assert (page["lines"], page["more"]) == (["line 5", "line 6", "line 7", "line 8"], True)
    last = await found(site, "GET", "/logs", lines=4, skip=8, since_s=300)
    assert (last["lines"], last["more"]) == (["line 0"], False)
    past = await found(site, "GET", "/logs", skip=9)
    assert (past["lines"], past["said"]) == ([], "no more log lines in the last 60s")
    assert (await found(site, "GET", "/logs", filter="LINE 3", app=APP))["lines"] == ["line 3"]
    assert (await ask(site, "GET", "/logs", status=400, lines=0)).json()["detail"].startswith("lines")


async def test_the_crashes_come_in_pages_too_and_name_where_each_report_is(site: Served) -> None:
    await up(site)
    none = (await found(site, "GET", "/crashes"))["said"]
    assert none.startswith("no crash of an app on ") and none.endswith("in the last 86400s")
    for n in range(3):
        crashed(site, f"Notes-{n}", APP if n else "com.example.other", coalitionName=group_of(BOOTED_UDID))
    page = await found(site, "GET", "/crashes", lines=1, app=APP)
    assert len(page["crashes"]) == 1 and page["more"] is True
    assert page["crashes"][0]["ended"] == "EXC_CRASH (SIGABRT)" and page["crashes"][0]["report"].endswith(".ips")
    assert len((await found(site, "GET", "/crashes"))["crashes"]) == 3


async def test_a_crash_on_another_simulator_or_on_none_it_names_is_not_told(site: Served) -> None:
    await up(site)
    crashed(site, "theirs", "com.example.unreleased", coalitionName=group_of(PRO_MAX_UDID))
    crashed(site, "nowhere", "com.example.unreleased")
    crashed(site, "folder", APP, procPath=f"/Users/USER/Library/Developer/CoreSimulator/Devices/{BOOTED_UDID}/data/N")
    page = await found(site, "GET", "/crashes")
    assert [Path(crash["report"]).stem for crash in page["crashes"]] == ["folder"]
    assert "unreleased" not in json.dumps(page) and page["more"] is False


@pytest.mark.parametrize("path", ["/x\x00.app", "/" + "a" * 5000 + ".app"], ids=["nul", "long"])
async def test_a_path_no_file_can_have_is_refused_in_words(site: Served, path: str) -> None:
    await up(site)
    answer = await ask(site, "POST", "/apps", {"path": path}, status=400)
    assert answer.headers[REFUSED_HEADER] == "bad_arguments"


@pytest.mark.parametrize("save", [False, True], ids=["compare", "save"])
@pytest.mark.parametrize("name", ["~nobody-of-that-name/x.png", "a" * 300 + ".png"], ids=["home", "long"])
async def test_a_picture_no_file_can_be_is_refused_in_words(site: Served, name: str, save: bool) -> None:
    await up(site)
    async with site.http() as http:
        answer = await http.post(f"{ROUTE}/checks/compare", json={"reference": name, "save_baseline": save})
    # Whether a name is too long is found as the path is read or as the file is, by the version of Python.
    assert answer.status_code == 400 or (answer.status_code in (404, 502) and "a" * 300 in name), answer.text
    assert answer.headers[REFUSED_HEADER] in ("bad_arguments", "not_found", "failed")


async def test_a_state_is_saved_and_put_back(site: Served) -> None:
    await up(site)
    assert (await found(site, "GET", "/state"))["baseline"] is None
    assert (await ask(site, "DELETE", "/state", status=404)).headers[REFUSED_HEADER] == "not_found"
    saved = await found(site, "PUT", "/state")
    assert saved["baseline"] and saved["drift"] == []
    assert "baseline: put back" in (await found(site, "DELETE", "/state"))["said"]


async def test_a_picture_is_kept_in_the_recordings_folder_by_its_label(site: Served) -> None:
    await up(site)
    kept = (await found(site, "POST", "/pictures", {"label": "Home screen"}))["pictures"][0]["saved"]
    assert Path(kept).parent == site.rig.root / "Movies" and kept.endswith("-home-screen.png")
    assert Path(kept).read_bytes().startswith(b"\x89PNG")
    assert "needs a letter or a digit" in (await ask(site, "POST", "/pictures", {"label": "!!"}, status=400)).text


async def test_pictures_of_one_second_are_all_kept(site: Served) -> None:
    await up(site)
    now = datetime(2026, 9, 30, 11, 50, tzinfo=timezone.utc)
    site.runtime.recordings._wall = lambda: now
    saved = [(await found(site, "POST", "/pictures", {"label": "Home"}))["pictures"] for _ in range(2)]
    first, second = (Path(one["saved"]) for [one] in saved)
    assert second.name == f"{first.stem}-2.png" and first.exists() and second.exists()
    listed = site.runtime.recordings.with_pictures(site.rig.config.get(scope()), [])
    assert {one["id"] for one in listed} == {first.name, second.name}


async def test_a_comparison_that_differs_is_an_answer_and_not_a_refusal(site: Served) -> None:
    await up(site)
    await found(site, "POST", "/checks/compare", {"save_baseline": True, "reference": "home.png"})
    same = await found(site, "POST", "/checks/compare", {"reference": "home.png"})
    assert same["passed"] is True
    (site.rig.root / "Movies" / "home.png").write_bytes(picture_of("red", "PNG"))
    differs = await found(site, "POST", "/checks/compare", {"reference": "home.png", "return_image": True})
    assert differs["passed"] is False and differs["pictures_shown"]


async def test_a_web_page_is_read_and_no_script_of_a_persons_is_run(site: Served) -> None:
    await up(site)
    assert "action is one of pages, dom" in (await ask(site, "POST", "/web", {"action": "eval"}, status=400)).text
    assert (await ask(site, "POST", "/web", {}, status=400)).status_code == 400
    # The rig's simulator has no web inspector, which is said as the tool says it.
    assert "web inspector" in (await ask(site, "POST", "/web", {"action": "pages"}, status=502)).text


async def test_a_check_there_is_no_such_of_is_not_found(site: Served) -> None:
    await up(site)
    await ask(site, "POST", "/checks/everything", {}, status=422)


# -- a device stopped meanwhile, and another one's guards --------------------------------------------------------------


@pytest.mark.parametrize(("method", "path", "body", "needs"), CALLS, ids=IDS)
async def test_a_device_stopped_since_the_person_pressed_stays_stopped(
    site: Served, monkeypatch: pytest.MonkeyPatch, method: str, path: str, body: Any, needs: Capability
) -> None:
    await up(site)
    call, asked = site.runtime.tools.call, len(site.rig.argv())

    async def stopped_first(*given: Any) -> Any:
        await site.runtime.manager.stop(scope(), shutdown_device=True)
        return await call(*given)

    monkeypatch.setattr(site.runtime.tools, "call", stopped_first)
    answer = await ask(site, method, path, body, status=409)
    assert answer.json()["detail"] == NOT_RUNNING and answer.headers[REFUSED_HEADER] == "unavailable"
    assert site.runtime.manager.instance(scope()) is None
    assert not [args for args in site.rig.argv()[asked:] if args[:2] == ("simctl", "boot")]


async def test_every_look_is_of_one_device_since_another_has_guards_of_its_own(site: Served) -> None:
    await up(site)
    other = await site.runtime.manager.ensure(scope(), PRO_MAX_UDID)
    assert other.task is not None
    await other.task
    other.busy = "running tests"
    asked = len(site.rig.argv())
    for udid in (PRO_MAX_UDID, SMALL_UDID):
        looks = {"devices": [udid], "appearance": ["dark"]}
        answer = await ask(site, "POST", "/checks/looks", looks, status=400)
        assert "of one device" in answer.json()["detail"] and answer.headers[REFUSED_HEADER] == "bad_arguments"
    assert len(site.rig.argv()) == asked and site.runtime.manager.instance(scope(), SMALL_UDID) is None
    by_name = await ask(site, "POST", "/checks/looks", {"appearance": ["dark"]}, status=409, udid=PRO_MAX_UDID)
    assert by_name.headers[REFUSED_HEADER] == "busy"


# -- a person beside agents ------------------------------------------------------------------------------------------


async def test_agents_wait_while_a_persons_check_runs_and_cannot_take_the_device_from_it(site: Served) -> None:
    instance = await up(site)
    person = Caller(scope(), key="person:tp-1", title=PERSON, person=True)
    site.runtime.drivers.take(person, instance, exclusive=False, steal=True)
    site.runtime.selections.bind(AGENT, instance.udid)
    result = await site.runtime.call(AGENT, "sim_app", {"action": "terminate", "bundle_id": APP, "steal": True})
    assert result["isError"] and "a person is checking" in result["content"][0]["text"]
    twice = await ask(site, "POST", "/checks/motion", {}, status=409)
    assert twice.headers[REFUSED_HEADER] == "busy"
    site.runtime.drivers.let_go(person.key, [instance])
    result = await site.runtime.call(AGENT, "sim_app", {"action": "terminate", "bundle_id": APP})
    assert not result["isError"]


async def test_agents_turned_off_leave_a_person_every_call_and_a_scope_with_no_simulator_none(site: Served) -> None:
    await up(site)
    site.rig.config.set(agent_tools=False)
    assert (await found(site, "GET", "/apps"))["apps"]
    site.rig.config.set(enabled=False)
    assert (await ask(site, "GET", "/apps", status=403)).headers[REFUSED_HEADER] == "not_allowed"


# -- what a viewer is offered, and a host that changes nothing -------------------------------------------------------


async def test_the_hello_says_what_has_a_route_and_no_connector_says_it_of_itself(site: Served) -> None:
    ticket = await site.started()
    async with site.screen(ticket) as ws:
        assert await ws.accepted()
        hello = await ws.text()
    assert {"rotate", "apps", "logs", "state", "checks"} <= set(hello["capabilities"])
    assert not SERVED & (idb.CAPABILITIES | native.CAPABILITIES | FULL_CONTROL | VIEW_ONLY)
    assert with_calls({Capability.LOGS}) == {Capability.LOGS}


def test_the_routes_of_before_are_all_there_and_the_new_ones_come_with_the_same_router(site: Served) -> None:
    router = create_http_router(lambda: site.runtime, site.door)
    paths = [getattr(route, "path", "") for route in router.routes]
    before = ("", "/capture", "/devices", "/device", "/device/settings", "/device/touch", "/recordings", "/recording")
    assert set(before) <= set(paths)
    alone = APIRouter()
    add_place_routes(alone, None, lambda: None)  # type: ignore[arg-type]
    assert set(paths[-len(alone.routes) :]) == {getattr(route, "path", "") for route in alone.routes}
    assert not {getattr(route, "path", "") for route in alone.routes} & set(before)
